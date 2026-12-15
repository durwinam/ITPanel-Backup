"""Subprocess and docker compose helpers."""
import shutil
import subprocess


def run(cmd, env=None, cwd=None, timeout=None, input_bytes=None):
    p = subprocess.run(cmd, env=env, cwd=cwd, timeout=timeout, input=input_bytes,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return p.returncode, p.stdout.decode(errors="replace"), p.stderr.decode(errors="replace")


_COMPOSE = None


def compose_base():
    global _COMPOSE
    if _COMPOSE is None:
        _COMPOSE = []
        if shutil.which("docker") and run(["docker", "compose", "version"])[0] == 0:
            _COMPOSE = ["docker", "compose"]
        elif shutil.which("docker-compose"):
            _COMPOSE = ["docker-compose"]
    return _COMPOSE


def compose(app_dir, *args, timeout=600):
    base = compose_base()
    if not base:
        return 127, "", "docker compose not found"
    return run(base + list(args), cwd=app_dir, timeout=timeout)
