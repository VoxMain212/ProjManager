import json
import os
import re
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get('PROJMANAGER_DATA_DIR', BASE_DIR / 'data')).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)
config_file = DATA_DIR / 'config.json'
try:
    local_config = json.loads(config_file.read_text(encoding='utf-8-sig')) if config_file.exists() else {}
except (OSError, ValueError) as exc:
    raise ImproperlyConfigured('Не удалось прочитать data/config.json. Проверьте формат JSON и права.') from exc
if not isinstance(local_config, dict):
    raise ImproperlyConfigured('data/config.json должен содержать объект JSON.')


def _flag(name, configured=False):
    if not isinstance(configured, bool):
        raise ImproperlyConfigured(f'{name}: локальное значение должно быть true или false.')
    raw = os.environ.get(name)
    if raw is None:
        return configured
    if raw not in {'0', '1'}:
        raise ImproperlyConfigured(f'{name} должен быть 0 или 1.')
    return raw == '1'


def _items(name, configured):
    raw = os.environ.get(name)
    if raw is not None:
        values = raw.split(',')
    elif isinstance(configured, list) and all(isinstance(item, str) for item in configured):
        values = configured
    else:
        raise ImproperlyConfigured(f'{name}: локальное значение должно быть списком строк.')
    return list(dict.fromkeys(item.strip() for item in values if item.strip()))


_DEFAULT_KEY = 'development-only-insecure-key'
SECRET_KEY = os.environ.get('PROJMANAGER_SECRET_KEY', local_config.get('secret_key', _DEFAULT_KEY))
DEBUG = _flag('PROJMANAGER_DEBUG', local_config.get('debug', not config_file.exists()))
if _flag('PROJMANAGER_REQUIRE_PRODUCTION') and DEBUG:
    raise ImproperlyConfigured('Рабочий запуск требует PROJMANAGER_DEBUG=0.')
if not isinstance(SECRET_KEY, str) or not SECRET_KEY.strip():
    raise ImproperlyConfigured('PROJMANAGER_SECRET_KEY должен содержать непустой секретный ключ.')
if not DEBUG and (SECRET_KEY == _DEFAULT_KEY or len(SECRET_KEY) < 50 or len(set(SECRET_KEY)) < 5):
    raise ImproperlyConfigured('Для рабочего запуска нужен случайный PROJMANAGER_SECRET_KEY длиной не менее 50 символов.')
ALLOWED_HOSTS = _items('PROJMANAGER_ALLOWED_HOSTS', local_config.get('allowed_hosts', ['127.0.0.1', 'localhost']))
if not DEBUG and (not ALLOWED_HOSTS or any('*' in host for host in ALLOWED_HOSTS)):
    raise ImproperlyConfigured('Для рабочего запуска укажите разрешённые имена или IP без *.')
BACKUP_ENABLED = _flag('PROJMANAGER_BACKUP_ENABLED', True)
BACKUP_TIME = os.environ.get('PROJMANAGER_BACKUP_TIME', '03:00')
if not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]', BACKUP_TIME):
    raise ImproperlyConfigured('PROJMANAGER_BACKUP_TIME должен быть в формате ЧЧ:ММ (00:00–23:59).')
try:
    BACKUP_KEEP = int(os.environ.get('PROJMANAGER_BACKUP_KEEP', '3'))
except ValueError as exc:
    raise ImproperlyConfigured('PROJMANAGER_BACKUP_KEEP должен быть целым числом.') from exc
if BACKUP_KEEP < 1:
    raise ImproperlyConfigured('PROJMANAGER_BACKUP_KEEP должен быть не меньше 1.')
CSRF_TRUSTED_ORIGINS = _items('PROJMANAGER_CSRF_ORIGINS', local_config.get('csrf_trusted_origins', []))
PROJECT_FOLDERS = local_config.get('project_folders', [])
if not isinstance(PROJECT_FOLDERS, list):
    raise ImproperlyConfigured('project_folders в data/config.json должен быть списком.')
_HTTPS = _flag('PROJMANAGER_HTTPS', local_config.get('https', False))
try:
    SECURE_HSTS_SECONDS = int(os.environ.get('PROJMANAGER_HSTS_SECONDS', '0'))
except ValueError as exc:
    raise ImproperlyConfigured('PROJMANAGER_HSTS_SECONDS должен быть целым числом.') from exc
if SECURE_HSTS_SECONDS < 0 or (SECURE_HSTS_SECONDS > 0 and not _HTTPS):
    raise ImproperlyConfigured('HSTS требует HTTPS и неотрицательного срока.')
INSTALLED_APPS = ['django.contrib.admin', 'django.contrib.auth', 'django.contrib.contenttypes', 'django.contrib.sessions', 'django.contrib.messages', 'django.contrib.staticfiles', 'catalog']
MIDDLEWARE = ['django.middleware.security.SecurityMiddleware', 'whitenoise.middleware.WhiteNoiseMiddleware', 'django.contrib.sessions.middleware.SessionMiddleware', 'django.middleware.common.CommonMiddleware', 'django.middleware.csrf.CsrfViewMiddleware', 'django.contrib.auth.middleware.AuthenticationMiddleware', 'django.contrib.messages.middleware.MessageMiddleware', 'django.middleware.clickjacking.XFrameOptionsMiddleware', 'catalog.middleware.PrivatePagesMiddleware']
ROOT_URLCONF = 'config.urls'
TEMPLATES = [{'BACKEND': 'django.template.backends.django.DjangoTemplates', 'DIRS': [BASE_DIR / 'templates'], 'APP_DIRS': True, 'OPTIONS': {'context_processors': ['django.template.context_processors.request', 'django.contrib.auth.context_processors.auth', 'django.contrib.messages.context_processors.messages', 'catalog.context_processors.navigation']}}]
WSGI_APPLICATION = 'config.wsgi.application'
DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': DATA_DIR / 'db.sqlite3', 'OPTIONS': {'timeout': 20}}}
AUTH_PASSWORD_VALIDATORS = [{'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'}, {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'}, {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'}, {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'}]
LANGUAGE_CODE = 'ru-ru'
TIME_ZONE = 'Asia/Yekaterinburg'
USE_I18N = True
USE_TZ = True
STATIC_URL = 'static/'
STATIC_ROOT = Path(os.environ.get('PROJMANAGER_STATIC_ROOT', BASE_DIR / 'staticfiles')).resolve()
STATICFILES_DIRS = [BASE_DIR / 'static']
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'customer_list'
LOGOUT_REDIRECT_URL = 'login'
MEDIA_ROOT = DATA_DIR / 'uploads'
DATA_UPLOAD_MAX_MEMORY_SIZE = 55 * 1024 * 1024

STORAGES = {'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'}, 'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage'}}
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = _HTTPS
CSRF_COOKIE_SECURE = _HTTPS
CSRF_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = 'DENY'
SECURE_CONTENT_TYPE_NOSNIFF = True
