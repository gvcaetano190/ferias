from django.core.management.base import BaseCommand

from apps.core.schedule_setup import ensure_default_q_schedules


class Command(BaseCommand):
    help = "Garante que as schedules padrao do Django Q existam no banco."

    def handle(self, *args, **options):
        created = ensure_default_q_schedules()
        self.stdout.write(self.style.SUCCESS(f"Schedules criadas: {created}"))
