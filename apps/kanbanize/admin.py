from django.contrib import admin

from apps.kanbanize.models import (
    KanbanizeAlertAudit,
    KanbanizeAlertState,
    KanbanizeColumnCache,
    KanbanizeLaneCache,
    KanbanizeWorkflowCache,
)


class ReadOnlyCacheAdmin(admin.ModelAdmin):
    readonly_fields = ("board_id", "synced_at", "raw_payload")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(KanbanizeWorkflowCache)
class KanbanizeWorkflowCacheAdmin(ReadOnlyCacheAdmin):
    list_display = ("board_id", "name", "workflow_id", "synced_at")
    list_filter = ("board_id",)
    search_fields = ("name", "workflow_id")
    ordering = ("board_id", "name")


@admin.register(KanbanizeColumnCache)
class KanbanizeColumnCacheAdmin(ReadOnlyCacheAdmin):
    list_display = ("board_id", "workflow_id", "name", "column_id", "synced_at")
    list_filter = ("board_id", "workflow_id")
    search_fields = ("name", "column_id")
    ordering = ("board_id", "workflow_id", "name", "column_id")


@admin.register(KanbanizeLaneCache)
class KanbanizeLaneCacheAdmin(ReadOnlyCacheAdmin):
    list_display = ("board_id", "workflow_id", "name", "lane_id", "synced_at")
    list_filter = ("board_id", "workflow_id")
    search_fields = ("name", "lane_id")
    ordering = ("board_id", "workflow_id", "name", "lane_id")


@admin.register(KanbanizeAlertAudit)
class KanbanizeAlertAuditAdmin(ReadOnlyCacheAdmin):
    readonly_fields = (
        "alert_type",
        "board_id",
        "card_id",
        "workflow_id",
        "column_id",
        "card_title",
        "current_position_since",
        "days_in_column",
        "payload",
        "notified_at",
    )
    list_display = ("alert_type", "card_id", "card_title", "days_in_column", "notified_at")
    list_filter = ("alert_type", "board_id", "workflow_id", "column_id")
    search_fields = ("card_id", "card_title")
    ordering = ("-notified_at",)


@admin.register(KanbanizeAlertState)
class KanbanizeAlertStateAdmin(ReadOnlyCacheAdmin):
    readonly_fields = (
        "alert_type",
        "board_id",
        "card_id",
        "workflow_id",
        "column_id",
        "card_title",
        "current_position_since",
        "days_in_column",
        "last_notified_at",
        "next_notification_at",
        "snoozed_until",
        "payload",
        "created_at",
        "updated_at",
    )
    list_display = ("alert_type", "card_id", "card_title", "days_in_column", "next_notification_at", "snoozed_until")
    list_filter = ("alert_type", "board_id", "workflow_id", "column_id")
    search_fields = ("card_id", "card_title")
    ordering = ("-updated_at",)
