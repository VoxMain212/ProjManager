"""Create installation settings without overwriting an existing installation."""
import argparse
import json
import os
import secrets
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument('--hosts', required=True, help='Comma-separated hostnames and IP addresses')
args = parser.parse_args()
root = Path(__file__).resolve().parent.parent
data = Path(os.environ.get('PROJMANAGER_DATA_DIR', root / 'data'))
data.mkdir(parents=True, exist_ok=True)
config = data / 'config.json'
hosts = list(dict.fromkeys(['localhost', '127.0.0.1'] + [s.strip() for s in args.hosts.split(',') if s.strip()]))
if '*' in hosts:
    parser.error('Wildcard host is not permitted')
if config.exists():
    print(f'Настройки уже существуют: {config}. Они не были изменены.')
else:
    with config.open('x', encoding='utf-8') as f:
        json.dump({'secret_key': secrets.token_urlsafe(64), 'debug': False, 'allowed_hosts': hosts}, f, ensure_ascii=False, indent=2)
    print(f'Настройки созданы: {config}')
