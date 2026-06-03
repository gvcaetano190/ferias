from __future__ import annotations

import json
import sys

from django.conf import settings
from django.db import connection
from django.db.utils import OperationalError, ProgrammingError


DEFAULT_Q_SCHEDULES = (
    {
        "name": "Sincronização Planilha",
        "func": "apps.sync.tasks.run_spreadsheet_sync",
        "schedule_type": "C",
        "cron": "0 5 * * 1-5",
        "kwargs": {"notify": True},
    },
    {
        "name": "Check Operacional Block",
        "func": "apps.block.tasks.run_operational_verification",
        "schedule_type": "C",
        "cron": "10 5 * * 1-5",
        "kwargs": {"notify": True},
    },
    {
        "name": "Execucao Final Block",
        "func": "apps.block.tasks.run_block_verification",
        "schedule_type": "C",
        "cron": "20 5 * * 1-5",
        "kwargs": {"notify": True, "require_operational_queue": True},
    },
    {
        "name": "Bom Dia Operacional do Bot",
        "func": "apps.lang.tasks.send_daily_summary",
        "schedule_type": "C",
        "cron": "0 8 * * 1-5",
        "kwargs": {"notify": True},
    },
)


def _should_skip_bootstrap() -> bool:
    skipped_commands = {
        "makemigrations",
        "migrate",
        "collectstatic",
        "createsuperuser",
        "test",
        "pytest",
    }
    return any(arg in skipped_commands for arg in sys.argv[1:])


def ensure_default_q_schedules() -> int:
    if _should_skip_bootstrap():
        return 0

    try:
        table_names = set(connection.introspection.table_names())
        if "django_q_schedule" not in table_names:
            return 0

        from django_q.models import Schedule

        created = 0
        cluster_name = settings.Q_CLUSTER.get("name") or ""
        for item in DEFAULT_Q_SCHEDULES:
            schedule, was_created = Schedule.objects.get_or_create(
                name=item["name"],
                defaults={
                    "func": item["func"],
                    "schedule_type": item["schedule_type"],
                    "cron": item["cron"],
                    "kwargs": json.dumps(item["kwargs"]),
                    "repeats": -1,
                    "cluster": cluster_name,
                },
            )
            if was_created:
                created += 1
            elif not schedule.cluster and cluster_name:
                schedule.cluster = cluster_name
                schedule.save(update_fields=["cluster"])
        return created
    except (OperationalError, ProgrammingError):
        return 0
