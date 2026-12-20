"""Convenient local supervisor; Docker Compose is the deployment supervisor."""
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import time
from server.processes import terminate_tree

ROOT = Path(__file__).resolve().parents[1]


def load_environment():
    path = ROOT / '.env'
    if not path.exists() and not os.environ.get('STUDIO_PASSWORD'):
        content = (ROOT / '.env.example').read_text(encoding='utf-8')
        content = content.replace('STUDIO_PASSWORD=\n', f'STUDIO_PASSWORD={secrets.token_urlsafe(32)}\n')
        with path.open('x', encoding='utf-8') as file:
            file.write(content)
        try:
            path.chmod(0o600)
        except OSError:
            pass
        print('Created .env with a unique workspace password. Open that file to sign in.', flush=True)
    if path.exists():
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                name, value = line.split('=', 1)
                os.environ.setdefault(name.strip(), value.strip().strip('"').strip("'"))
    if len(os.environ.get('STUDIO_PASSWORD', '')) < 16:
        raise SystemExit('Set STUDIO_PASSWORD in .env to at least 16 characters.')
    os.environ.setdefault('HF_HUB_DISABLE_TELEMETRY', '1')
    os.environ.setdefault('DO_NOT_TRACK', '1')
    os.environ.setdefault('TOKENIZERS_PARALLELISM', 'false')


def main():
    os.chdir(ROOT)
    load_environment()
    if not (ROOT / 'frontend' / 'dist' / 'index.html').is_file():
        raise SystemExit('Build the UI first: cd frontend && npm ci && npm run build')
    stopping = False
    children = []

    def stop(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    try:
        children.append(subprocess.Popen([sys.executable, '-m', 'uvicorn', 'server.api:app',
            '--host', '127.0.0.1', '--port', '8080', '--no-proxy-headers'], start_new_session=os.name != 'nt'))
        children.append(subprocess.Popen([sys.executable, '-m', 'server.worker'], start_new_session=os.name != 'nt'))
        print('Local Model Studio: http://localhost:8080', flush=True)
        print('Workspace password: STUDIO_PASSWORD in .env. Press Ctrl+C to stop.', flush=True)
        while not stopping:
            if any(child.poll() is not None for child in children):
                raise SystemExit('A service stopped unexpectedly; review its output above.')
            time.sleep(0.5)
    finally:
        for child in reversed(children):
            terminate_tree(child, timeout=20)


if __name__ == '__main__':
    main()
