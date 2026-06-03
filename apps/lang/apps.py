from django.apps import AppConfig
from django.core.signals import request_started


class LangConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.lang"
    verbose_name = "Lang"

    def ready(self) -> None:
        from apps.lang.queue_maintenance import clear_whatsapp_runtime_queue_once

        request_started.connect(
            clear_whatsapp_runtime_queue_once,
            dispatch_uid="lang_clear_whatsapp_runtime_queue_once",
        )
