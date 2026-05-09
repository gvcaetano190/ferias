import os
import sys
from pathlib import Path

from django.core.wsgi import get_wsgi_application
from waitress import serve


BASE_DIR = Path(__file__).resolve().parents[2]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "project.settings")

application = get_wsgi_application()


if __name__ == "__main__":
    host = os.environ.get("DJANGO_HOST", "0.0.0.0")
    port = int(os.environ.get("DJANGO_PORT", "8000"))
    threads = int(os.environ.get("DJANGO_THREADS", "8"))
    serve(application, host=host, port=port, threads=threads)
