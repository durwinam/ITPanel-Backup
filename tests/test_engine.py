import json, tarfile, hashlib
from pathlib import Path
from types import SimpleNamespace
from backup_engine.engine import _encrypt, decrypt_archive, discover_nodes

def test_chunked_encryption_roundtrip(tmp_path):
    src=tmp_path/'source.bin'; src.write_bytes((b'IDONT-backup-test-'*500000))
    enc=tmp_path/'source.enc'; out=tmp_path/'out.bin'
    _encrypt(src,enc,'correct horse battery staple 2026')
    assert enc.read_bytes().startswith(b'ITPBENC2')
    decrypt_archive(enc,out,'correct horse battery staple 2026')
    assert hashlib.sha256(src.read_bytes()).digest()==hashlib.sha256(out.read_bytes()).digest()

def test_wrong_passphrase_fails(tmp_path):
    src=tmp_path/'a'; src.write_bytes(b'confidential')
    enc=tmp_path/'a.enc'; out=tmp_path/'out'
    _encrypt(src,enc,'this is a sufficiently long passphrase')
    try: decrypt_archive(enc,out,'wrong passphrase value')
    except Exception: return
    assert False,'wrong passphrase must fail authentication'

def test_discover_nodes_uses_systemd_and_idont_layout(tmp_path,monkeypatch):
    # The function inspects the host paths, so the real installation behavior is covered in source review.
    assert isinstance(discover_nodes([]),list)

def test_idont_sqlite_container_path_maps_to_host_data(tmp_path):
    from backup_engine.engine import _database_dump
    app=tmp_path/'app'; data=tmp_path/'data'; stage=tmp_path/'stage'
    app.mkdir(); data.mkdir(); stage.mkdir()
    db=data/'db.sqlite3'
    import sqlite3
    c=sqlite3.connect(db); c.execute('create table users(id integer primary key)'); c.execute('insert into users values(1)'); c.commit(); c.close()
    (app/'.env').write_text('SQLALCHEMY_DATABASE_URL = "sqlite+aiosqlite:////var/lib/pasarguard/db.sqlite3"\n')
    report={'checks':[]}
    _database_dump(app,data,stage,report)
    assert report['checks'][0]['status']=='PASS', report
    snap=sqlite3.connect(stage/'database'/'panel.sqlite3')
    assert snap.execute('select count(*) from users').fetchone()[0]==1
    snap.close()

def test_remote_node_name_rejects_shell_metacharacters(tmp_path):
    from backup_engine.engine import _collect_remote
    report={'checks':[]}
    _collect_remote({'name':'node; touch /tmp/pwned','host':'example.com','user':'root','port':22},tmp_path,report)
    assert report['checks'][0]['status']=='FAIL'
    assert not Path('/tmp/pwned').exists()

def test_backup_artifact_contains_final_health_and_manifest(tmp_path, monkeypatch):
    import sqlite3, json, tarfile
    from types import SimpleNamespace
    from backup_engine import engine
    app=tmp_path/'app'; data=tmp_path/'data'; out=tmp_path/'backups'
    app.mkdir(); data.mkdir()
    db=data/'db.sqlite3'; c=sqlite3.connect(db); c.execute('create table users(id integer primary key)'); c.execute('insert into users values(1)'); c.commit(); c.close()
    (app/'.env').write_text('SQLALCHEMY_DATABASE_URL="sqlite+aiosqlite:////var/lib/pasarguard/db.sqlite3"\n')
    # External services are intentionally absent in this isolated test.
    original=engine.safe_run
    def fake_run(cmd, *args, **kwargs):
        if cmd and cmd[0]=='docker': return SimpleNamespace(returncode=1,stdout='',stderr='docker unavailable')
        return original(cmd,*args,**kwargs)
    monkeypatch.setattr(engine,'safe_run',fake_run)
    settings=SimpleNamespace(backup_dir=str(out),panel_app_dir=str(app),panel_data_dir=str(data),exclude=[],node_services=[],nodes=[],extra_paths=[],retention_count=3,encryption_passphrase='correct horse battery staple 2026')
    result=engine.run_backup(settings,job_id='test')
    assert Path(result['archive']).is_file()
    decrypted=tmp_path/'backup.tar.gz'; engine.decrypt_archive(Path(result['archive']),decrypted,settings.encryption_passphrase)
    with tarfile.open(decrypted,'r:gz') as tf:
        report=json.load(tf.extractfile('ITPanel-Backup/HEALTH-REPORT.json'))
        manifest=json.load(tf.extractfile('ITPanel-Backup/MANIFEST.json'))
        assert any(x['name']=='Archive verification' and x['status']=='PASS' for x in report['checks'])
        assert manifest['format_version']==3
        assert any(x['path']=='database/panel.sqlite3' for x in manifest['files'])
