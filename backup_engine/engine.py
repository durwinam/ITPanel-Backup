from __future__ import annotations
import os, re, json, glob, time, socket, hashlib, tarfile, shutil, sqlite3, subprocess, fnmatch, datetime, urllib.parse, tempfile, ipaddress
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

VERSION='0.4.0'
SENSITIVE_NAMES={'.env','.env.production','.env.local','id_rsa','id_ed25519','ssl_key.pem','privkey.pem'}

def utc(): return datetime.datetime.now(datetime.timezone.utc).isoformat()
def digest(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()
def safe_run(cmd, timeout=300, env=None):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout, env=env, check=False)
def check(report,name,status,detail): report['checks'].append({'name':name,'status':status,'detail':str(detail)[:1500]})
def parse_env(path):
    result={}
    try:
        for line in Path(path).read_text(errors='replace').splitlines():
            line=line.strip()
            if not line or line.startswith('#') or '=' not in line: continue
            k,v=line.split('=',1); result[k.strip()]=v.strip().strip('"\'')
    except OSError: pass
    return result

def discover_nodes(configured):
    names=set(configured)
    # IDONT-NODE install.sh uses /opt/$NODE_NAME, /etc/$NODE_NAME, /var/lib/$NODE_NAME and $NODE_NAME.service.
    for unit in glob.glob('/etc/systemd/system/*.service'):
        name=Path(unit).name[:-8]
        if (Path('/opt')/name).exists() and (Path('/etc')/name).exists() and (Path('/var/lib')/name).exists(): names.add(name)
    for p in Path('/opt').glob('*'):
        if p.is_dir() and (Path('/etc')/p.name/'.env').exists() and (Path('/var/lib')/p.name).exists(): names.add(p.name)
    return sorted(names)

def _copy(src:Path,dst:Path,exclude,report,label):
    if not src.exists(): check(report,label,'WARN',f'Not found: {src}'); return False
    try:
        dst.parent.mkdir(parents=True,exist_ok=True)
        def ignore(d,names):
            ignored=[]
            for n in names:
                q=str(Path(d)/n)
                if any(fnmatch.fnmatch(q,p) for p in exclude): ignored.append(n)
                try:
                    if (Path(d)/n).is_socket() or (Path(d)/n).is_fifo(): ignored.append(n)
                except OSError: pass
            return ignored
        if src.is_dir(): shutil.copytree(src,dst,symlinks=True,dirs_exist_ok=True,ignore=ignore,copy_function=shutil.copy2)
        else: shutil.copy2(src,dst,follow_symlinks=False)
        check(report,label,'PASS',f'Captured {src}'); return True
    except Exception as e: check(report,label,'FAIL',f'{src}: {type(e).__name__}: {e}'); return False

def _sqlite_snapshot(db:Path,out:Path):
    out.parent.mkdir(parents=True,exist_ok=True)
    src=sqlite3.connect(f'file:{db}?mode=ro',uri=True,timeout=30)
    dst=sqlite3.connect(out)
    try: src.backup(dst); result=dst.execute('PRAGMA integrity_check').fetchone()[0]
    finally: dst.close(); src.close()
    if result!='ok': raise RuntimeError(f'SQLite integrity_check: {result}')

def _docker_database_container(app:Path, host:str):
    """Resolve a database container from the active Compose project, never by guessing a random DB."""
    compose=app/'docker-compose.yml'
    if not compose.is_file(): return None
    project='idontpanel'
    try:
        raw=safe_run(['docker','compose','--project-directory',str(app),'-f',str(compose),'ps','-q'],timeout=30)
        if raw.returncode: return None
        ids=[x.strip() for x in raw.stdout.splitlines() if x.strip()]
        for cid in ids:
            ins=safe_run(['docker','inspect','--format','{{.Name}} {{.Config.Image}} {{json .Config.Labels}}',cid],timeout=15)
            if ins.returncode: continue
            line=ins.stdout.lower()
            if any(x in line for x in ('postgres','timescale','timescaledb')):
                return cid
    except Exception: return None
    return None

def _database_dump(app:Path,data:Path,stage:Path,report):
    env_file=app/'.env'
    env=parse_env(env_file)
    url=env.get('SQLALCHEMY_DATABASE_URL') or env.get('DATABASE_URL')
    if not url:
        check(report,'Panel database dump','FAIL','No SQLALCHEMY_DATABASE_URL or DATABASE_URL in detected Panel .env; cannot certify database backup.')
        return
    normalized=url.replace('postgresql+asyncpg://','postgresql://').replace('postgresql+psycopg://','postgresql://').replace('mysql+asyncmy://','mysql://')
    u=urllib.parse.urlparse(normalized); scheme=u.scheme.lower()
    try:
        if scheme.startswith('sqlite'):
            raw=urllib.parse.unquote(url.split('///',1)[-1].split('?',1)[0]); configured=Path(raw); candidates=[]
            container_root=Path('/var/lib/pasarguard')
            if configured.is_absolute():
                try: candidates.append(data/configured.relative_to(container_root))
                except ValueError: pass
                candidates.append(configured)
            else: candidates.extend([app/configured,data/configured])
            candidates.append(data/'db.sqlite3')
            db=next((x for x in candidates if x.exists()),None)
            if not db: raise FileNotFoundError(f'Configured SQLite path {configured} cannot be resolved under {data}; refusing an unverified copy.')
            try: db.resolve().relative_to(data.resolve())
            except ValueError: raise RuntimeError(f'SQLite database resolves outside IDONT persistent data directory: {db}')
            out=stage/'database'/'panel.sqlite3'; _sqlite_snapshot(db,out)
            check(report,'Panel database dump','PASS',f'SQLite online snapshot; integrity_check=ok; source={db}')
        elif scheme in ('postgres','postgresql'):
            dbname=urllib.parse.unquote(u.path.lstrip('/')); user=urllib.parse.unquote(u.username or '')
            if not dbname or not user: raise RuntimeError('PostgreSQL URL must include database and username.')
            password=urllib.parse.unquote(u.password or ''); host=u.hostname or '127.0.0.1'; port=str(u.port or 5432)
            target=stage/'database'/'panel.dump'; target.parent.mkdir(parents=True,exist_ok=True)
            envp=os.environ.copy(); envp['PGPASSWORD']=password; envp['PGCONNECT_TIMEOUT']='10'
            cmd=['pg_dump','-Fc','-h',host,'-p',port,'-U',user,'-d',dbname]
            cid=None; host_error=''
            try: proc=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=1200,env=envp)
            except FileNotFoundError as exc:
                proc=None; host_error=str(exc)
            source='host pg_dump'
            if proc is None or proc.returncode:
                if proc is not None: host_error=proc.stderr.decode(errors='replace')[-1000:]
                cid=_docker_database_container(app,host)
                if not cid: raise RuntimeError('Host pg_dump unavailable/failed and no active PostgreSQL/TimescaleDB container was resolved from the Panel Compose project: '+host_error)
                dcmd=['docker','exec','-e',f'PGPASSWORD={password}','-e','PGCONNECT_TIMEOUT=10',cid,'pg_dump','-Fc','-U',user,'-d',dbname]
                proc=subprocess.run(dcmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=1200)
                source='docker exec pg_dump'
                if proc.returncode: raise RuntimeError('Container pg_dump failed: '+proc.stderr.decode(errors='replace')[-1000:])
            if not proc.stdout: raise RuntimeError('PostgreSQL dump is empty.')
            target.write_bytes(proc.stdout)
            try: v=safe_run(['pg_restore','-l',str(target)],timeout=120)
            except FileNotFoundError: v=None
            if v is None or v.returncode:
                if cid:
                    v=subprocess.run(['docker','exec','-i',cid,'pg_restore','-l'],input=proc.stdout,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=120)
                    if v.returncode: raise RuntimeError('Container pg_restore validation failed: '+v.stderr.decode(errors='replace')[-700:])
                else: raise RuntimeError('pg_restore validation unavailable/failed: '+(v.stderr if v else 'pg_restore binary not installed'))
            # Global roles/tablespaces are separate from pg_dump and are essential to a full cluster reconstruction.
            globals_path=stage/'database'/'postgres-globals.sql'
            gcmd=['pg_dumpall','--globals-only','-h',host,'-p',port,'-U',user]
            try: gp=subprocess.run(gcmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=600,env=envp)
            except FileNotFoundError: gp=None
            if gp is None or gp.returncode:
                if cid is None: cid=_docker_database_container(app,host)
                if cid:
                    gp=subprocess.run(['docker','exec','-e',f'PGPASSWORD={password}',cid,'pg_dumpall','--globals-only','-U',user],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=600)
                elif gp is None: raise RuntimeError('pg_dumpall is not installed and no PostgreSQL container could be resolved.')
            if gp.returncode:
                raise RuntimeError('Database dump succeeded but global roles/tablespaces could not be exported; backup is not complete: '+gp.stderr.decode(errors='replace')[-900:])
            globals_path.write_bytes(gp.stdout)
            if not gp.stdout.strip(): raise RuntimeError('PostgreSQL globals dump is empty.')
            check(report,'Panel database dump','PASS',f'PostgreSQL custom dump and globals dump validated; source={source}; pg_restore -l passed.')
        elif scheme in ('mysql','mariadb'):
            dbname=urllib.parse.unquote(u.path.lstrip('/')); user=urllib.parse.unquote(u.username or '')
            if not dbname or not user: raise RuntimeError('MySQL URL must include database and username.')
            target=stage/'database'/'panel.sql'; target.parent.mkdir(parents=True,exist_ok=True)
            envm=os.environ.copy(); envm['MYSQL_PWD']=urllib.parse.unquote(u.password or '')
            cmd=['mysqldump','--single-transaction','--routines','--triggers','--events','--hex-blob','--databases',dbname,'-h',u.hostname or '127.0.0.1','-P',str(u.port or 3306),'-u',user]
            proc=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=1200,env=envm)
            if proc.returncode: raise RuntimeError(proc.stderr.decode(errors='replace')[-1200:])
            if not proc.stdout.strip(): raise RuntimeError('mysqldump returned empty output')
            target.write_bytes(proc.stdout)
            check(report,'Panel database dump','PASS','MySQL/MariaDB logical dump includes database DDL, routines, triggers, events and binary-safe values.')
        else: raise RuntimeError('Unsupported database scheme: '+scheme)
    except Exception as e: check(report,'Panel database dump','FAIL',f'{type(e).__name__}: {e}')

def _collect_remote(node,stage,report):
    name=node['name']; host=node['host']; user=node.get('user','root'); port=int(node.get('port',22))
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,29}',name):
        check(report,f'Remote Node {name}','FAIL','Unsafe Node instance name; only 1-30 letters, digits, dot, underscore and hyphen are accepted.'); return
    if not re.fullmatch(r'[A-Za-z0-9_.:-]{1,253}',host) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,32}',user) or not 1<=port<=65535:
        check(report,f'Remote Node {name}','FAIL','Invalid SSH host, username or port.'); return
    key=node.get('identity_file'); known=node.get('known_hosts_file')
    if not key or not known or not Path(key).is_file() or not Path(known).is_file():
        check(report,f'Remote Node {name}','FAIL','SSH identity or pinned known_hosts file missing. Refusing insecure host-key bypass.'); return
    remote_cmd="set -eu; for p in /opt/"+name+" /etc/"+name+" /var/lib/"+name+" /etc/systemd/system/"+name+".service; do test -e \"$p\" || { echo \"required Node path missing: $p\" >&2; exit 41; }; done; sudo -n tar -czf - /opt/"+name+" /etc/"+name+" /var/lib/"+name+" /etc/systemd/system/"+name+".service --ignore-failed-read /etc/letsencrypt /etc/ssl/private /etc/wireguard /etc/mtg /usr/local/bin/xray /usr/local/bin/mtg /usr/local/share/xray"
    cmd=['ssh','-i',key,'-p',str(port),'-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o',f'UserKnownHostsFile={known}','-o','ConnectTimeout=12',f'{user}@{host}',remote_cmd]
    try: p=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=1800)
    except (FileNotFoundError,subprocess.TimeoutExpired) as e:
        check(report,f'Remote Node {name}','FAIL',f'SSH collection could not run: {type(e).__name__}: {e}'); return
    if p.returncode: check(report,f'Remote Node {name}','FAIL',p.stderr.decode(errors='replace')[-1000:]); return
    dest=stage/'remote-nodes'/name/'node-files.tar.gz'; dest.parent.mkdir(parents=True,exist_ok=True); dest.write_bytes(p.stdout)
    # Reject unsafe archive entries before any future consumer sees it.
    try:
        import io
        with tarfile.open(fileobj=io.BytesIO(p.stdout),mode='r:gz') as tf:
            for m in tf.getmembers():
                if m.name.startswith('/') or '..' in Path(m.name).parts: raise RuntimeError('unsafe path in remote tar')
        check(report,f'Remote Node {name}','PASS',f'Collected remote Node archive ({len(p.stdout)} bytes), strict host-key checking enabled.')
    except Exception as e: check(report,f'Remote Node {name}','FAIL',f'Invalid remote archive: {e}')

def _encrypt(src:Path,dst:Path,passphrase:str):
    if not passphrase or len(passphrase)<16: raise ValueError('Encryption passphrase must be at least 16 characters.')
    salt=os.urandom(16); kdf=Scrypt(salt=salt,length=32,n=2**15,r=8,p=1); key=kdf.derive(passphrase.encode())
    cipher=AESGCM(key); chunk_size=4*1024*1024
    # ITPBENC2: magic(8), salt(16), then [plain_length(4), nonce(12), ciphertext+tag] records.
    with open(src,'rb') as inp, open(dst,'wb') as out:
        out.write(b'ITPBENC2'+salt); index=0
        while True:
            block=inp.read(chunk_size)
            if not block: break
            nonce=os.urandom(12); aad=index.to_bytes(8,'big')
            encrypted=cipher.encrypt(nonce,block,aad)
            out.write(len(block).to_bytes(4,'big')); out.write(nonce); out.write(encrypted)
            index+=1
        out.write((0).to_bytes(4,'big'))
    os.chmod(dst,0o600)

def decrypt_archive(src:Path,dst:Path,passphrase:str):
    with open(src,'rb') as inp:
        if inp.read(8)!=b'ITPBENC2': raise ValueError('Unknown or unsupported encrypted archive format')
        salt=inp.read(16)
        if len(salt)!=16: raise ValueError('Truncated encryption header')
        key=Scrypt(salt=salt,length=32,n=2**15,r=8,p=1).derive(passphrase.encode()); cipher=AESGCM(key)
        with open(dst,'wb') as out:
            index=0
            while True:
                raw=inp.read(4)
                if len(raw)!=4: raise ValueError('Truncated encrypted chunk length')
                size=int.from_bytes(raw,'big')
                if size==0: break
                if size>4*1024*1024: raise ValueError('Invalid encrypted chunk size')
                nonce=inp.read(12); payload=inp.read(size+16)
                if len(nonce)!=12 or len(payload)!=size+16: raise ValueError('Truncated encrypted chunk')
                out.write(cipher.decrypt(nonce,payload,index.to_bytes(8,'big'))); index+=1
            if inp.read(1): raise ValueError('Unexpected trailing bytes after encrypted archive')

def run_backup(settings,job_id='manual',progress=None):
    def say(s):
        if progress: progress(s)
    base=Path(settings.backup_dir); base.mkdir(parents=True,exist_ok=True,mode=0o700); os.chmod(base,0o700)
    stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    work=Path(tempfile.mkdtemp(prefix='itpb-stage-')); stage=work/'ITPanel-Backup'; stage.mkdir()
    report={'format':'ITPanel-Backup','format_version':3,'tool_version':VERSION,'job_id':job_id,'created_at':utc(),'hostname':socket.gethostname(),'checks':[],'warnings':[]}
    try:
        say('Discovering Panel and Node installations')
        app=Path(settings.panel_app_dir); data=Path(settings.panel_data_dir)
        # Never silently fall back to a PasarGuard installation: this tool targets IDONT only.
        # IDONT data path only; do not capture similarly named legacy products.
        ok_app=_copy(app,stage/'panel'/'app',settings.exclude,report,'Panel application and .env')
        ok_data=_copy(data,stage/'panel'/'data',settings.exclude,report,'Panel persistent data')
        if not ok_app or not ok_data: report['warnings'].append('Panel application/data root missing; backup cannot be complete.')
        _database_dump(app,data,stage,report)
        # Capture the exact deployed Compose definition and all adjacent env/override files.
        compose=app/'docker-compose.yml'
        if compose.is_file():
            _copy(compose,stage/'deployment'/'docker-compose.yml',settings.exclude,report,'Active Docker Compose definition')
            for pattern in ('docker-compose.*.yml','compose*.yaml','compose*.yml','.env*'):
                for candidate in app.glob(pattern):
                    if candidate.is_file() and candidate != app/'.env':
                        _copy(candidate,stage/'deployment'/candidate.name,settings.exclude,report,'Compose override or deployment environment '+candidate.name)
            cfg=safe_run(['docker','compose','--project-directory',str(app),'-f',str(compose),'config'],timeout=60)
            if cfg.returncode==0:
                (stage/'deployment'/'compose-resolved.yml').write_text(cfg.stdout)
                os.chmod(stage/'deployment'/'compose-resolved.yml',0o600)
                check(report,'Resolved Docker Compose configuration','PASS','Resolved deployment configuration captured; file may contain secrets and is encrypted with the archive.')
            else: check(report,'Resolved Docker Compose configuration','FAIL',cfg.stderr[-1000:])
        else: check(report,'Active Docker Compose definition','FAIL',f'Missing {compose}; cannot guarantee container/volume reconstruction.')
        # Preserve backup utility settings separately because they are intentionally outside Panel DATA_DIR.
        backup_cfg=Path('/etc/itpanel-backup/config.json')
        if backup_cfg.is_file(): _copy(backup_cfg,stage/'backup-tool'/'config.json',settings.exclude,report,'Backup utility configuration (encrypted in archive)')
        # Preserve the installer-declared service and systemd configuration.
        for p in ['/etc/systemd/system/idontpanel.service','/usr/local/bin/idontpanel','/usr/local/lib/idontpanel-scripts','/etc/docker/daemon.json']:
            if Path(p).exists(): _copy(Path(p),stage/'system'/p.lstrip('/'),settings.exclude,report,'Panel system integration '+p)
        # Capture configured Node service names plus discover actual IDONT multi-instances.
        names=discover_nodes(settings.node_services)
        if not names and not any(n.enabled for n in settings.nodes): check(report,'IDONT Node inventory','WARN','No local Node instance or configured remote SSH Node was detected. Remote Panel records are retained in the Panel database, but remote filesystem capture requires SSH credentials.')
        for name in names:
            found_roots=0
            for root in ['/opt','/etc','/var/lib']:
                p=Path(root)/name
                if p.exists():
                    found_roots+=1; _copy(p,stage/'nodes'/name/root.strip('/') ,settings.exclude,report,f'Node {name} {root}')
                else: check(report,f'Node {name} {root}','WARN',f'Expected IDONT multi-instance path is missing: {p}')
            unit=Path('/etc/systemd/system')/(name+'.service')
            if unit.exists(): _copy(unit,stage/'nodes'/name/'systemd'/unit.name,settings.exclude,report,f'Node {name} systemd unit')
            else: check(report,f'Node {name} systemd unit','WARN',f'Expected service unit missing: {unit}')
            status=safe_run(['systemctl','is-active',name+'.service'],timeout=15)
            status_text=status.stdout.strip() or status.stderr.strip()
            (stage/'nodes'/name/'service-status.txt').write_text(status_text)
            check(report,f'Node {name} service state','PASS' if status.returncode==0 and status_text=='active' else 'WARN',status_text or 'systemctl did not return a service state')
        # TLS system paths are captured only if present; never silently skip private key material.
        for p in ['/etc/letsencrypt','/etc/ssl/private']:
            if Path(p).exists(): _copy(Path(p),stage/'system'/p.lstrip('/'),settings.exclude,report,'TLS material '+p)
        for p in ['/etc/wireguard','/etc/mtg','/usr/local/bin/xray','/usr/local/bin/mtg','/usr/local/share/xray']:
            if Path(p).exists(): _copy(Path(p),stage/'system'/p.lstrip('/'),settings.exclude,report,'Node runtime asset '+p)
        for p in settings.extra_paths:
            _copy(Path(p),stage/'extra'/Path(p).name,settings.exclude,report,'Configured extra path '+p)
        for node in settings.nodes:
            if node.enabled: say('Collecting remote Node '+node.name); _collect_remote(node.model_dump(),stage,report)
        # Runtime inventory aids reconstruction but is not treated as a data backup.
        try:
            d=safe_run(['docker','ps','-a','--no-trunc','--format','{{.Names}}\t{{.Image}}\t{{.Status}}'],timeout=20)
            if d.returncode==0:
                (stage/'runtime').mkdir(exist_ok=True); (stage/'runtime'/'docker-containers.tsv').write_text(d.stdout)
                check(report,'Docker inventory','PASS','Container inventory captured; volume data is backed up only through configured persistent paths.')
                panel_state=safe_run(['docker','inspect','--format','{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}','idontpanel'],timeout=20)
                if panel_state.returncode==0: check(report,'IDONT PANEL runtime','PASS' if panel_state.stdout.strip().startswith('running') and 'unhealthy' not in panel_state.stdout.lower() else 'WARN',panel_state.stdout.strip())
                else: check(report,'IDONT PANEL runtime','WARN','Container idontpanel not found; source and persistent data collection still proceeded.')
            else: check(report,'Docker inventory','WARN',d.stderr.strip() or 'Docker unavailable')
        except FileNotFoundError: check(report,'Docker inventory','WARN','Docker CLI not installed; container inventory unavailable.')
        except subprocess.TimeoutExpired: check(report,'Docker inventory','WARN','Docker inventory command timed out.')
        report['complete']=all(x['status']=='PASS' for x in report['checks']) and not report['warnings']
        report['health']='HEALTHY' if report['complete'] else 'INCOMPLETE'
        say('Building manifest and verifying archive')
        files=[]
        for p in sorted(stage.rglob('*')):
            st=p.lstat()
            if p.is_symlink():
                files.append({'path':str(p.relative_to(stage)),'type':'symlink','target':os.readlink(p),'size':st.st_size,'mode':oct(st.st_mode & 0o777),'uid':st.st_uid,'gid':st.st_gid,'mtime':st.st_mtime})
            elif p.is_file():
                files.append({'path':str(p.relative_to(stage)),'type':'file','size':st.st_size,'sha256':digest(p),'mode':oct(st.st_mode & 0o777),'uid':st.st_uid,'gid':st.st_gid,'mtime':st.st_mtime})
        manifest={'format':report['format'],'format_version':3,'tool_version':VERSION,'created_at':report['created_at'],'hostname':report['hostname'],'files':files,'checks':report['checks'],'complete':report['complete'],'restore_note':'No in-place restore is implemented. Verify via isolated restore drill before production recovery.'}
        (stage/'MANIFEST.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False))
        (stage/'HEALTH-REPORT.json').write_text(json.dumps(report,indent=2,ensure_ascii=False))
        safe_job=re.sub(r'[^A-Za-z0-9_-]','_',str(job_id))[:24]
        raw=base/f'ITPanel-Backup-{stamp}-{safe_job}.tar.gz'
        tar_cmd=['tar','--acls','--xattrs','--xattrs-include=*','--numeric-owner','-czf',str(raw),'-C',str(work),'ITPanel-Backup']
        tar_result=safe_run(tar_cmd,timeout=3600)
        if tar_result.returncode: raise RuntimeError('GNU tar failed while preserving ownership/ACL/xattrs: '+tar_result.stderr[-1500:])
        # Verify gzip/tar, member safety, and hashes against manifest.
        with tarfile.open(raw,'r:gz') as tf:
            members=tf.getmembers(); nameset={m.name for m in members}
            for m in members:
                if m.name.startswith('/') or '..' in Path(m.name).parts: raise RuntimeError('Unsafe archive member path: '+m.name)
            for item in files:
                member='ITPanel-Backup/'+item['path']
                try: archived=tf.getmember(member)
                except KeyError: raise RuntimeError('Archive member missing: '+member)
                if item['type']=='symlink':
                    if not archived.issym() or archived.linkname!=item['target']: raise RuntimeError('Archive symlink mismatch: '+member)
                    continue
                f=tf.extractfile(member)
                if f is None: raise RuntimeError('Cannot read archived file: '+member)
                h=hashlib.sha256()
                for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
                if h.hexdigest()!=item['sha256']: raise RuntimeError('Archive content hash mismatch: '+member)
        check(report,'Archive verification','PASS',f'{len(members)} members; every manifest file SHA-256 verified.')
        # Rebuild health report after verification result.
        report['complete']=all(x['status']=='PASS' for x in report['checks']) and not report['warnings']
        report['health']='HEALTHY' if report['complete'] else 'INCOMPLETE'
        # Put the final archive-verification result inside the encrypted artifact too.
        (stage/'HEALTH-REPORT.json').write_text(json.dumps(report,indent=2,ensure_ascii=False))
        final_files=[]
        for item_path in sorted(stage.rglob('*')):
            st=item_path.lstat()
            if item_path.name=='MANIFEST.json': continue
            if item_path.is_symlink(): final_files.append({'path':str(item_path.relative_to(stage)),'type':'symlink','target':os.readlink(item_path),'size':st.st_size})
            elif item_path.is_file(): final_files.append({'path':str(item_path.relative_to(stage)),'type':'file','size':st.st_size,'sha256':digest(item_path)})
        manifest.update({'files':final_files,'checks':report['checks'],'complete':report['complete'],'health':report['health']})
        (stage/'MANIFEST.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False))
        raw.unlink(missing_ok=True)
        tar_result=safe_run(tar_cmd,timeout=3600)
        if tar_result.returncode: raise RuntimeError('GNU tar failed while writing final verified archive: '+tar_result.stderr[-1500:])
        # Read-back the final artifact and verify every file listed in its final manifest.
        with tarfile.open(raw,'r:gz') as final_tf:
            final_manifest=json.load(final_tf.extractfile('ITPanel-Backup/MANIFEST.json'))
            for item in final_manifest['files']:
                member='ITPanel-Backup/'+item['path']; info=final_tf.getmember(member)
                if item['type']=='symlink':
                    if not info.issym() or info.linkname!=item['target']: raise RuntimeError('Final archive symlink mismatch: '+member)
                else:
                    stream=final_tf.extractfile(member)
                    if stream is None: raise RuntimeError('Final archive member unreadable: '+member)
                    h=hashlib.sha256()
                    for block in iter(lambda:stream.read(1024*1024),b''): h.update(block)
                    if h.hexdigest()!=item['sha256']: raise RuntimeError('Final archive SHA-256 mismatch: '+member)
        encrypted=base/(raw.name+'.enc')
        _encrypt(raw,encrypted,settings.encryption_passphrase)
        raw.unlink()
        report['archive']={'file':str(encrypted),'size':encrypted.stat().st_size,'sha256':digest(encrypted),'encrypted':True,'format':'ITPBENC2 + scrypt + AES-256-GCM chunk authentication'}
        (stage/'HEALTH-REPORT.json').write_text(json.dumps(report,indent=2,ensure_ascii=False))
        # Store a sidecar report beside the encrypted artifact; it contains no secrets.
        encrypted.with_suffix(encrypted.suffix+'.health.json').write_text(json.dumps(report,indent=2,ensure_ascii=False))
        os.chmod(encrypted.with_suffix(encrypted.suffix+'.health.json'),0o600)
        # retention: only delete old tool-owned encrypted artifacts and their sidecars.
        old=sorted(base.glob('ITPanel-Backup-*.tar.gz.enc'),key=lambda p:p.stat().st_mtime,reverse=True)
        for p in old[max(1,int(settings.retention_count)):]:
            p.unlink(missing_ok=True); p.with_suffix(p.suffix+'.health.json').unlink(missing_ok=True)
        return {'archive':str(encrypted),'report':report,'raw_size':encrypted.stat().st_size}
    finally: shutil.rmtree(work,ignore_errors=True)
