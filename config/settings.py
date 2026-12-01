"""
Django settings for config project.
"""

import os
import warnings
from pathlib import Path
import dj_database_url
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

LOCAL_EVAL_SECRET_KEY = 'django-insecure-local-evaluation-only-do-not-use-in-hosted-production'


def resolve_secret_key(env=None):
    """
    Resolve SECRET_KEY from environment variables:
    - Use DJANGO_SECRET_KEY if provided.
    - When DATABASE_URL is NOT set (local SQLite evaluation mode), use built-in
      local-only key and emit a RuntimeWarning.
    - When DATABASE_URL IS set (hosted mode), raise ImproperlyConfigured.
    """
    env_map = os.environ if env is None else env
    secret_key = (env_map.get('DJANGO_SECRET_KEY') or '').strip()
    if secret_key:
        return secret_key

    database_url = (env_map.get('DATABASE_URL') or '').strip()
    if not database_url:
        warnings.warn(
            "DJANGO_SECRET_KEY is not set; using built-in local-only secret key for local SQLite evaluation only.",
            RuntimeWarning,
            stacklevel=2,
        )
        return LOCAL_EVAL_SECRET_KEY

    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY environment variable is required when DATABASE_URL is set."
    )


# Security & Debug
# DEBUG defaults to False unless explicitly enabled via DJANGO_DEBUG=true
DEBUG = os.environ.get('DJANGO_DEBUG', 'False').lower() in ('true', '1', 'yes', 'on')

SECRET_KEY = resolve_secret_key()

allowed_hosts_str = os.environ.get('DJANGO_ALLOWED_HOSTS', '127.0.0.1,localhost')
ALLOWED_HOSTS = [h.strip() for h in allowed_hosts_str.split(',') if h.strip()]

# Proxy SSL Header (when behind reverse proxy e.g. Heroku, Render, AWS ALB, Nginx)
if os.environ.get('BEHIND_PROXY', '').lower() in ('true', '1', 'yes', 'on') or os.environ.get('SECURE_PROXY_SSL_HEADER'):
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

# Application definition
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'whitenoise.runserver_nostatic',
    'django.contrib.staticfiles',
    'corsheaders',
    'rest_framework',
    'rest_framework.authtoken',
    'warehouse',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# Database configuration
DATABASE_URL = os.environ.get('DATABASE_URL')
if DATABASE_URL:
    DATABASES = {
        'default': dj_database_url.config(
            default=DATABASE_URL,
            conn_max_age=600,
            conn_health_checks=True,
        )
    }
else:
    sqlite_path_env = os.environ.get('SQLITE_PATH', 'db.sqlite3')
    sqlite_path = Path(sqlite_path_env)
    if not sqlite_path.is_absolute():
        sqlite_path = BASE_DIR / sqlite_path
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': sqlite_path,
        }
    }

AUTH_USER_MODEL = 'warehouse.User'

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Kolkata'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATIC_ROOT.mkdir(exist_ok=True)
STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage',
    },
}
WHITENOISE_MANIFEST_STRICT = False

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# CORS configuration: from environment variable only
cors_origins_str = os.environ.get('CORS_ALLOWED_ORIGINS', '')
if cors_origins_str:
    if cors_origins_str.strip() == '*':
        CORS_ALLOW_ALL_ORIGINS = True
    else:
        CORS_ALLOWED_ORIGINS = [o.strip() for o in cors_origins_str.split(',') if o.strip()]
else:
    CORS_ALLOWED_ORIGINS = []

# Django REST Framework configuration
# Login throttle rate configurable via LOGIN_THROTTLE_RATE env var (default: 120/min)
login_throttle_rate = os.environ.get('LOGIN_THROTTLE_RATE', '120/min')
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework.authentication.TokenAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_THROTTLE_CLASSES': [],
    'DEFAULT_THROTTLE_RATES': {
        'login': login_throttle_rate,
        'anon': login_throttle_rate,
    },
    'EXCEPTION_HANDLER': 'warehouse.exceptions.custom_exception_handler',
}
