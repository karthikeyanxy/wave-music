import os
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent.parent
# Demo fallback keeps local runs working with zero setup. For any real
# deployment, set DJANGO_SECRET_KEY to a long random value and DJANGO_DEBUG=0.
SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "django-insecure-wave-music-demo-key-change-for-production",
)
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = ["*"]
INSTALLED_APPS = [
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "music",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]
ROOT_URLCONF = "waveproject.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [], "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
                "music.context_processors.user_library",
        "music.context_processors.sidebar_data",
    ]},
}]
WSGI_APPLICATION = "waveproject.wsgi.application"
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}
AUTH_PASSWORD_VALIDATORS = []
LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
# Allow POSTs (likes, Google connect, forms) from local runs. The
# request's own host is always trusted by Django, so phone access over
# Wi-Fi (http://<your-PC-IP>:8000) works without entries here. If you
# demo through an HTTPS tunnel or deploy on a domain, add that origin
# via WAVE_CSRF_TRUSTED_ORIGINS (comma-separated), e.g.
# WAVE_CSRF_TRUSTED_ORIGINS="https://your-tunnel.example,https://your-domain.example".
CSRF_TRUSTED_ORIGINS = [
    o.strip() for o in os.environ.get(
        "WAVE_CSRF_TRUSTED_ORIGINS",
        "http://127.0.0.1:8000,http://localhost:8000",
    ).split(",") if o.strip()
]
GOOGLE_OAUTH_CLIENT_ID = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "")
GOOGLE_OAUTH_CLIENT_SECRET = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET", "")
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "/login/"
YOUTUBE_API_KEY = os.environ.get("YOUTUBE_API_KEY", "")
# Live YouTube Music client (InnerTube). Set WAVE_YT_LIVE=0 to force the offline catalogue.
WAVE_YT_LIVE = os.environ.get("WAVE_YT_LIVE", "1") != "0"
# Only for networks with a TLS-inspecting proxy whose CA Python cannot verify.
WAVE_STREAM_NOCHECK_CERT = os.environ.get("WAVE_STREAM_NOCHECK_CERT", "0") == "1"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/"
