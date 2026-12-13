from __future__ import annotations
import json, os
from pathlib import Path
from pydantic import BaseModel, Field, field_validator

ROOT = Path(os.getenv('ITPB_HOME', '/var/lib/itpanel-backup'))
CONFIG_FILE = Path(os.getenv('ITPB_CONFIG', '/etc/itpanel-backup/config.json'))

class Node(BaseModel):
    name: str
    host: str
    user: str = 'root'
    port: int = Field(default=22, ge=1, le=65535)
    identity_file: str
    known_hosts_file: str
    enabled: bool = True

    @field_validator('name')
    @classmethod
    def valid_name(cls, value):
        import re
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,29}', value): raise ValueError('Unsafe Node instance name')
        return value

    @field_validator('host')
    @classmethod
    def valid_host(cls, value):
        import re
        if not re.fullmatch(r'[A-Za-z0-9_.:-]{1,253}', value): raise ValueError('Invalid SSH host')
        return value

class Settings(BaseModel):
    bind_host: str = '127.0.0.1'
    bind_port: int = 8787
    panel_app_dir: str = '/opt/idontpanel'
    panel_data_dir: str = '/var/lib/idontpanel'
    node_services: list[str] = Field(default_factory=list)
    nodes: list[Node] = Field(default_factory=list)
    extra_paths: list[str] = Field(default_factory=list)
    exclude: list[str] = Field(default_factory=lambda: ['*/.git/*','*/__pycache__/*','*/.venv/*','*/venv/*','*/node_modules/*','*/.cache/*','*/tmp/*'])
    backup_dir: str = str(ROOT / 'backups')
    retention_count: int = 14
    schedule_cron: str = ''
    telegram_bot_token: str = ''
    telegram_chat_id: str = ''
    telegram_api_base: str = 'https://api.telegram.org'
    encryption_passphrase: str = ''
    admin_username: str = 'admin'
    admin_password_hash: str = ''
    session_secret: str = ''

    @classmethod
    def load(cls):
        data = {}
        if CONFIG_FILE.exists():
            data = json.loads(CONFIG_FILE.read_text())
        return cls(**data)

    def save(self):
        CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = CONFIG_FILE.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.model_dump(), indent=2))
        os.chmod(tmp, 0o600)
        tmp.replace(CONFIG_FILE)
