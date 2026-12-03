import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
# Environment variables override the local installation configuration.
import json
DATA_DIR = Path(os.environ.get('PROJMANAGER_DATA_DIR', BASE_DIR / 'data'))
DATA_DIR.mkdir(parents=True, exist_ok=True)
config_file = DATA_DIR / 'config.json'
local_config = json.loads(config_file.read_text(encoding='utf-8')) if config_file.exists() else {}
SECRET_KEY = os.environ.get('PROJMANAGER_SECRET_KEY', local_config.get('secret_key', 'development-only-insecure-key'))
DEBUG = os.environ.get('PROJMANAGER_DEBUG', str(int(local_config.get('debug', True)))) == '1'
if not DEBUG and SECRET_KEY == 'development-only-insecure-key':
    raise RuntimeError('Set PROJMANAGER_SECRET_KEY when DEBUG is disabled')
ALLOWED_HOSTS = [s.strip() for s in os.environ.get('PROJMANAGER_ALLOWED_HOSTS', ','.join(local_config.get('allowed_hosts', ['127.0.0.1', 'localhost']))).split(',') if s.strip()]
CSRF_TRUSTED_ORIGINS = [s.strip() for s in os.environ.get('PROJMANAGER_CSRF_ORIGINS', '').split(',') if s.strip()]
INSTALLED_APPS = ['django.contrib.admin', 'django.contrib.auth', 'django.contrib.contenttypes', 'django.contrib.sessions', 'django.contrib.messages', 'django.contrib.staticfiles', 'catalog']
MIDDLEWARE = ['django.middleware.security.SecurityMiddleware', 'whitenoise.middleware.WhiteNoiseMiddleware', 'django.contrib.sessions.middleware.SessionMiddleware', 'django.middleware.common.CommonMiddleware', 'django.middleware.csrf.CsrfViewMiddleware', 'django.contrib.auth.middleware.AuthenticationMiddleware', 'django.contrib.messages.middleware.MessageMiddleware', 'django.middleware.clickjacking.XFrameOptionsMiddleware']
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
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [BASE_DIR / 'static']
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'customer_list'
LOGOUT_REDIRECT_URL = 'login'
MEDIA_ROOT = DATA_DIR / 'uploads'
DATA_UPLOAD_MAX_MEMORY_SIZE = 55 * 1024 * 1024

STORAGES = {'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'}, 'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage'}}
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = 'DENY'
SECURE_CONTENT_TYPE_NOSNIFF = True
