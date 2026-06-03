from __future__ import annotations

import os
from pathlib import Path

from project.env import load_env_file

import warnings
try:
    from langchain_core._api.deprecation import LangChainPendingDeprecationWarning
    warnings.filterwarnings("ignore", category=LangChainPendingDeprecationWarning)
except ImportError:
    pass

# O projeto usa views/ORM sincronos sobre SQLite. Em alguns fluxos locais com
# Playwright/LangGraph pode existir um loop async ativo no processo do servidor,
# e o Django bloquearia acesso normal a sessao/auth sem esta permissao.
os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")


BASE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BASE_DIR.parent

ENV = {}
ENV.update(load_env_file(REPO_ROOT / ".env"))
ENV.update(load_env_file(BASE_DIR / ".env"))


def env(key: str, default: str) -> str:
    return ENV.get(key, default)


SECRET_KEY = env(
    "DJANGO_SECRET_KEY",
    "django-insecure-controle-ferias-dev-key-change-me",
)
DEBUG = env("DJANGO_DEBUG", "true").lower() == "true"
ALLOWED_HOSTS = ["*"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "apps.accesses.apps.AccessesConfig",
    "apps.core.apps.CoreConfig",
    "apps.notifications.apps.NotificationsConfig",
    "apps.scheduler.apps.SchedulerConfig",
    "apps.block.apps.BlockConfig",
    "apps.people.apps.PeopleConfig",
    "apps.sync.apps.SyncConfig",
    "apps.passwords.apps.PasswordsConfig",
    "apps.dashboard.apps.DashboardConfig",
    "apps.reports.apps.ReportsConfig",
    "apps.lang.apps.LangConfig",
    "apps.totvs.apps.TotvsConfig",
    "apps.kanbanize.apps.KanbanizeConfig",
    "django_q",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "project.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.context_processors.global_settings",
            ],
        },
    },
]

WSGI_APPLICATION = "project.wsgi.application"
ASGI_APPLICATION = "project.asgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": env(
            "DJANGO_DATABASE_PATH",
            str(BASE_DIR / "data" / "controle_ferias_django.sqlite"),
        ),
        "OPTIONS": {
            "timeout": 30,
        },
    }
}

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

DATA_UPLOAD_MAX_MEMORY_SIZE = int(env("DJANGO_DATA_UPLOAD_MAX_MEMORY_SIZE", str(10 * 1024 * 1024)))
FILE_UPLOAD_MAX_MEMORY_SIZE = int(env("DJANGO_FILE_UPLOAD_MAX_MEMORY_SIZE", str(10 * 1024 * 1024)))

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard:home"
LOGOUT_REDIRECT_URL = "login"

DATA_DIR = BASE_DIR / "data"
DOWNLOAD_DIR = DATA_DIR / "downloads"
PENDING_SYNC_CSV = DATA_DIR / "pendencias_sync_ferias.csv"
LOG_DIR = DATA_DIR / "logs"
LANG_KNOWLEDGE_DIR = DATA_DIR / "lang_knowledge"
GOOGLE_SERVICE_ACCOUNT_FILE = BASE_DIR / env(
    "GOOGLE_SERVICE_ACCOUNT_FILE",
    "config/credentials/credenciais.json",
)
DEFAULT_ACCESS_SYSTEMS = ["AD PRIN", "VPN", "Gmail", "Admin", "Metrics", "TOTVS"]
GOOGLE_SHEETS_URL = env(
    "GOOGLE_SHEETS_URL",
    "https://docs.google.com/spreadsheets/d/1oIgONGE3W7E1sFFNWun3bUY6Ys3JVSK1/edit",
)

LOG_DIR.mkdir(parents=True, exist_ok=True)

Q_CLUSTER = {
    "name": "controle_ferias",
    "workers": 2,
    "recycle": 500,
    "timeout": 300,
    "retry": 360,
    "compress": True,
    "save_limit": 250,
    "queue_limit": 500,
    "cpu_affinity": 1,
    "label": "Django Q2",
    "orm": "default",
}

# Screenshot do dashboard (Playwright)
DASHBOARD_SCREENSHOT_TOKEN = env(
    "DASHBOARD_SCREENSHOT_TOKEN",
    "troca-esse-token-secreto-agora",
)
DASHBOARD_SCREENSHOT_BASE_URL = env(
    "DASHBOARD_SCREENSHOT_BASE_URL",
    "http://127.0.0.1:8000",
)

# ── Bot WhatsApp ──────────────────────────────────────────────────────────────
# JID do grupo autorizado. Só mensagens desse grupo serão processadas.
# Deixe vazio para aceitar de qualquer origem (não recomendado).
BOT_ALLOWED_GROUP = env("BOT_ALLOWED_GROUP", "120363423378738083@g.us")
LANG_WHATSAPP_USE_MODEL_ROUTER = env("LANG_WHATSAPP_USE_MODEL_ROUTER", "true").lower() == "true"
LANG_WHATSAPP_FORCE_MODEL_ROUTER = env("LANG_WHATSAPP_FORCE_MODEL_ROUTER", "true").lower() == "true"
LANG_WHATSAPP_USE_MEMORY_AGENT = env("LANG_WHATSAPP_USE_MEMORY_AGENT", "false").lower() == "true"
LANG_WHATSAPP_SEND_PRESENCE = env("LANG_WHATSAPP_SEND_PRESENCE", "true").lower() == "true"
LANG_WHATSAPP_PRESENCE_DELAY_MS = int(env("LANG_WHATSAPP_PRESENCE_DELAY_MS", "1500"))
LANG_WHATSAPP_CLEAR_QUEUE_ON_START = env("LANG_WHATSAPP_CLEAR_QUEUE_ON_START", "false").lower() == "true"
LANG_WHATSAPP_SEND_TIMEOUT_SECONDS = int(env("LANG_WHATSAPP_SEND_TIMEOUT_SECONDS", "60"))
LANG_WHATSAPP_SEND_ATTEMPTS = int(env("LANG_WHATSAPP_SEND_ATTEMPTS", "2"))
LANG_WHATSAPP_SEND_RETRY_DELAY_SECONDS = float(env("LANG_WHATSAPP_SEND_RETRY_DELAY_SECONDS", "1.0"))
LANG_WHATSAPP_STALE_PROCESSING_SECONDS = int(env("LANG_WHATSAPP_STALE_PROCESSING_SECONDS", "600"))
LANG_WHATSAPP_PRESENCE_TIMEOUT_SECONDS = int(env("LANG_WHATSAPP_PRESENCE_TIMEOUT_SECONDS", "3"))

# ── DocuSign / Auth interativo ───────────────────────────────────────────────
DOCUSIGN_HOME_URL = env("DOCUSIGN_HOME_URL", "https://apps.docusign.com/send/home")
DOCUSIGN_STATE_FILE = BASE_DIR / env("DOCUSIGN_STATE_FILE", "data/docusign/state.json")
DOCUSIGN_BROWSER_PROFILE_DIR = BASE_DIR / env("DOCUSIGN_BROWSER_PROFILE_DIR", "data/docusign/browser_profile")
DOCUSIGN_HEADLESS = env("DOCUSIGN_HEADLESS", "false").lower() == "true"
DOCUSIGN_DOWNLOAD_DIR = BASE_DIR / env("DOCUSIGN_DOWNLOAD_DIR", "data/docusign/downloads")
DOCUSIGN_SEARCH_PREFIXES = tuple(
    item.strip().lower()
    for item in env("DOCUSIGN_SEARCH_PREFIXES", "printi").split(",")
    if item.strip()
)
DOCUSIGN_AUTH_BASE_URL = env("DOCUSIGN_AUTH_BASE_URL", DASHBOARD_SCREENSHOT_BASE_URL)
DOCUSIGN_AUTH_SIGNING_SALT = env("DOCUSIGN_AUTH_SIGNING_SALT", "docusign-auth")

# ── Lang / LM Studio ──────────────────────────────────────────────────────────
LMSTUDIO_BASE_URL = env("LMSTUDIO_BASE_URL", "http://127.0.0.1:1234/v1")
LMSTUDIO_MODEL = env("LMSTUDIO_MODEL", "qwen/qwen3.5-9b")
LMSTUDIO_EMBEDDING_MODEL = env("LMSTUDIO_EMBEDDING_MODEL", LMSTUDIO_MODEL)
LMSTUDIO_API_KEY = env("LMSTUDIO_API_KEY", "lm-studio")
LMSTUDIO_TIMEOUT_SECONDS = int(env("LMSTUDIO_TIMEOUT_SECONDS", "120"))
LANGGRAPH_SQLITE_CHECKPOINT_ENABLED = env("LANGGRAPH_SQLITE_CHECKPOINT_ENABLED", "false").lower() == "true"
LMSTUDIO_ENABLE_THINKING = env("LMSTUDIO_ENABLE_THINKING", "true").lower() == "true"
LMSTUDIO_REASONING_EFFORT = env("LMSTUDIO_REASONING_EFFORT", "medium")
LANG_DEFAULT_PROFILE = env("LANG_DEFAULT_PROFILE", "normal")
TOTVS_USERNAME = env("TOTVS_USERNAME", "")
TOTVS_PASSWORD = env("TOTVS_PASSWORD", "")
NINJAONE_CLIENT_ID = env("NINJAONE_CLIENT_ID", "")
NINJAONE_CLIENT_SECRET = env("NINJAONE_CLIENT_SECRET", "")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        },
    },
    "handlers": {
        "writeback_file": {
            "class": "logging.FileHandler",
            "filename": str(LOG_DIR / "writeback.log"),
            "formatter": "verbose",
            "encoding": "utf-8",
        },
    },
    "loggers": {
        "apps.shared.services.sheets_writeback": {
            "handlers": ["writeback_file"],
            "level": "INFO",
            "propagate": True,
        },
        "apps.block.business_service": {
            "handlers": ["writeback_file"],
            "level": "INFO",
            "propagate": True,
        },
    },
}
