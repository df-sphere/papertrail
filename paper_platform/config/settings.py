import os
from pathlib import Path
from .environment import flag, load_config, validate_production

load_config()

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_ROOT = os.environ.get('PAPER_FRONTEND_ROOT')  # Optional staged build for isolated browser validation.
RUNTIME = Path(os.environ.get('PAPER_RUNTIME', BASE_DIR / '.runtime' / 'preview'))
DEBUG = not flag('PAPER_PRODUCTION')
DEMO_LOGIN = flag('PAPER_DEMO_LOGIN')
SECRET_KEY = os.environ.get('PAPER_SECRET_KEY', 'local-synthetic-preview-only')
ALLOWED_HOSTS = [host.strip() for host in os.environ.get('PAPER_HOSTS', 'localhost,127.0.0.1,testserver').split(',')]
if not DEBUG:
    validate_production(SECRET_KEY, ALLOWED_HOSTS, RUNTIME)
RUNTIME.mkdir(parents=True, exist_ok=True, mode=0o700)
ROOT_URLCONF = 'config.urls'
INSTALLED_APPS = ['django.contrib.auth', 'django.contrib.contenttypes', 'django.contrib.sessions', 'rest_framework', 'workspace']
MIDDLEWARE = ['django.middleware.security.SecurityMiddleware', 'django.contrib.sessions.middleware.SessionMiddleware', 'django.middleware.common.CommonMiddleware', 'django.middleware.csrf.CsrfViewMiddleware', 'django.contrib.auth.middleware.AuthenticationMiddleware', 'django.middleware.clickjacking.XFrameOptionsMiddleware']
MIDDLEWARE.append('workspace.middleware.JSONRequestMiddleware')
DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': RUNTIME / 'accounts.sqlite3', 'OPTIONS': {'timeout': 30}}}
if os.environ.get('PGDATABASE'):
    DATABASES = {'default': {'ENGINE': 'django.db.backends.postgresql', 'NAME': os.environ['PGDATABASE'], 'USER': os.environ.get('PGUSER', ''), 'PASSWORD': os.environ.get('PGPASSWORD', ''), 'HOST': os.environ.get('PGHOST', ''), 'PORT': os.environ.get('PGPORT', '5432'), 'OPTIONS': {'sslmode': os.environ.get('PGSSLMODE', 'prefer')}}}
if not DEBUG and DATABASES['default']['ENGINE'].endswith('sqlite3'):
    raise RuntimeError('Production requires PostgreSQL; SQLite is local-preview only')
ARCHIVE_ROOT = RUNTIME / 'common'
PRIVATE_ROOT = RUNTIME / 'private'
UPSTREAM_SYNC_INTERVAL = max(5, int(os.environ.get('PAPER_SYNC_INTERVAL', '60')))
UPSTREAM_GIT_TIMEOUT = max(1, int(os.environ.get('PAPER_GIT_TIMEOUT', '15')))
ALLOW_LOCAL_GIT_REMOTES = flag('PAPER_ALLOW_LOCAL_GIT_REMOTES') and DEBUG
SSH_KNOWN_HOSTS_FILE = os.environ.get('PAPER_SSH_KNOWN_HOSTS', '')
REST_FRAMEWORK = {'DEFAULT_AUTHENTICATION_CLASSES': ['workspace.auth.AgentAuthentication', 'rest_framework.authentication.SessionAuthentication'], 'DEFAULT_PERMISSION_CLASSES': ['workspace.permissions.WorkspacePermission'], 'EXCEPTION_HANDLER': 'workspace.views.exception_handler'}
PASSWORD_HASHERS = ['django.contrib.auth.hashers.PBKDF2PasswordHasher']
AUTH_PASSWORD_VALIDATORS = [{'NAME': 'workspace.passwords.PasswordBoundsValidator'}, {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'}, {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'}, {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 12}}, {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'}]
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_SSL_REDIRECT = not DEBUG
X_FRAME_OPTIONS = 'DENY'
SECURE_HSTS_SECONDS = 3600 if not DEBUG else 0
# Do not apply HSTS to unrelated subdomains or request browser preload enrollment.
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
# This installation owns one hostname, not its parent domain or other sites.
# These two opt-in policies are intentionally off; all other deployment warnings
# remain fatal in the installer and service preflight.
SILENCED_SYSTEM_CHECKS = ['security.W005', 'security.W021']
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'same-origin'
SESSION_COOKIE_AGE = 3600 * 8
DATA_UPLOAD_MAX_MEMORY_SIZE = 16 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = DATA_UPLOAD_MAX_MEMORY_SIZE
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
USE_TZ = True

# One server-side sender for all users. The optional private file survives tmux
# restarts without relying on the tmux server's inherited environment.
from .email_settings import load_email_settings
_email_settings = load_email_settings(RUNTIME)
RESEND_API_KEY = _email_settings['RESEND_API_KEY']
PAPER_EMAIL_FROM = _email_settings['PAPER_EMAIL_FROM']
PAPER_PUBLIC_URL = _email_settings['PAPER_PUBLIC_URL'].rstrip('/')
PAPER_EMAIL_INTERVAL = max(10, int(os.environ.get('PAPER_EMAIL_INTERVAL', '30')))
