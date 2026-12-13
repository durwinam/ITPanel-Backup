#!/usr/bin/env python3
"""Compatibility adapter: original upstream UI -> IDONT backup engine."""
from pathlib import Path
import json, os, sys
sys.path.insert(0, "/usr/local/lib/itpanel-backup")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from types import SimpleNamespace
class NodeConfig(dict):
    def model_dump(self): return dict(self)
from backup_engine.engine import run_backup

VERSION = "0.4.0"
CONFIG = Path(os.environ.get("ITPB_CONFIG", "/etc/itpanel-backup/config.json"))
STATE = Path(os.environ.get("ITPB_STATE", "/var/lib/itpanel-backup"))

def _split_file_into_chunks(path, chunk_size=45*1024*1024):
    src=Path(path); chunks=[]
    with src.open("rb") as f:
        index=1
        while True:
            block=f.read(chunk_size)
            if not block: break
            part=src.with_name(src.name+f".part{index:04d}")
            part.write_bytes(block); os.chmod(part,0o600); chunks.append(str(part)); index+=1
    return {"chunks":chunks}

def create_backup(include_node=True):
    data = json.loads(CONFIG.read_text()) if CONFIG.exists() else {}
    # The Web Panel stores its Telegram settings separately. Backup engine reads
    # only local configuration; credentials remain mode 0600 in the config.
    settings = SimpleNamespace(
        backup_dir=data.get("backup_dir", str(STATE / "backups")),
        panel_app_dir=data.get("panel_app_dir", "/opt/idontpanel"),
        panel_data_dir=data.get("panel_data_dir", "/var/lib/idontpanel"),
        node_services=data.get("node_services", []) if include_node else [],
        nodes=[NodeConfig(x) for x in data.get("nodes", [])] if include_node else [],
        extra_paths=data.get("extra_paths", []),
        exclude=data.get("exclude", ['*/.git/*','*/__pycache__/*','*/.venv/*','*/venv/*','*/node_modules/*','*/.cache/*','*/tmp/*']),
        retention_count=int(data.get("retention_count", 14)),
        encryption_passphrase=data.get("encryption_passphrase", ""),
    )
    result = run_backup(settings, job_id="web-panel")
    report = result.get("report", {})
    return result["archive"]

if __name__ == "__main__":
    import argparse
    ap=argparse.ArgumentParser(description="ITPanel-Backup")
    ap.add_argument("--set", action="store_true", help="Open config path")
    ap.add_argument("--version", action="store_true")
    ap.add_argument("command", nargs="?", choices=["update"])
    args=ap.parse_args()
    if args.version: print("ITPanel-Backup 0.4.0")
    elif args.set: print(str(CONFIG))
    elif args.command == "update":
        updater = Path("/usr/local/lib/itpanel-backup/update.sh")
        if not updater.is_file():
            updater = Path(__file__).resolve().parent / "tools" / "update.sh"
        if not updater.is_file():
            raise SystemExit("ITPanel-Backup updater is missing. Reinstall from https://github.com/durwinam/ITPanel-Backup")
        os.execv("/bin/bash", ["/bin/bash", str(updater)])
    else:
        archive=create_backup(True)
        print(archive)
