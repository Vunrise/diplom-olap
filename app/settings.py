"""Настройки локальной версии «Контура угроз»."""
import os
from pathlib import Path
import secrets

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / '.env')

SECRET_KEY = os.getenv('DJANGO_SECRET_KEY') or secrets.token_urlsafe(50)
DEBUG = os.getenv('DJANGO_DEBUG') == '1'
ALLOWED_HOSTS = ['127.0.0.1', 'localhost', '[::1]']
ROOT_URLCONF = 'app.urls'
INSTALLED_APPS = ['app']
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.middleware.common.CommonMiddleware',
    'app.middleware.RequestLimits',
    'django.middleware.csrf.CsrfViewMiddleware',
]
CSRF_FAILURE_VIEW = 'app.middleware.csrf_error'
TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'APP_DIRS': True,
    'OPTIONS': {'context_processors': ['django.template.context_processors.request']},
}]

# Подключение к PostgreSQL и транзакции остаются в db.py.
LANGUAGE_CODE = 'ru'
TIME_ZONE = 'Europe/Moscow'
USE_TZ = True
STATIC_URL = '/static/'
STATIC_ROOT = ROOT / 'app' / 'static'
WHITENOISE_STATIC_PREFIX = 'static/'
MAX_UPLOAD_MB = int(os.getenv('MAX_UPLOAD_MB', '10'))
DATA_UPLOAD_MAX_MEMORY_SIZE = (MAX_UPLOAD_MB + 1) * 1024 * 1024
