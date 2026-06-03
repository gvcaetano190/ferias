import os

from django.core.asgi import get_asgi_application


os.environ.setdefault("DJANGO_SETTINGS_MODULE", "project.settings")
# Este projeto ainda roda majoritariamente com views/ORM sincronos sobre SQLite.
# Em ambientes ASGI locais (ex: LangGraph Studio/dev servers) o middleware de sessao
# pode ser resolvido dentro de um contexto async e o Django bloqueia esse acesso.
# Permitimos esse uso para manter o painel/admin funcionando nesses servidores.
os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")

application = get_asgi_application()
