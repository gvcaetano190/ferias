from django.db import models


class KanbanizeWorkflowCache(models.Model):
    board_id = models.PositiveIntegerField(db_index=True)
    workflow_id = models.PositiveIntegerField()
    name = models.CharField(max_length=255, db_index=True)
    raw_payload = models.JSONField(default=dict, blank=True)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Workflow Kanbanize"
        verbose_name_plural = "Workflows Kanbanize"
        constraints = [
            models.UniqueConstraint(
                fields=("board_id", "workflow_id"),
                name="uniq_kanbanize_workflow_board_workflow",
            ),
        ]
        ordering = ("board_id", "name")

    def __str__(self) -> str:
        return f"Board {self.board_id} | {self.name} ({self.workflow_id})"


class KanbanizeColumnCache(models.Model):
    board_id = models.PositiveIntegerField(db_index=True)
    column_id = models.PositiveIntegerField()
    workflow_id = models.PositiveIntegerField(null=True, blank=True, db_index=True)
    name = models.CharField(max_length=255, db_index=True)
    raw_payload = models.JSONField(default=dict, blank=True)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Coluna Kanbanize"
        verbose_name_plural = "Colunas Kanbanize"
        constraints = [
            models.UniqueConstraint(
                fields=("board_id", "column_id"),
                name="uniq_kanbanize_column_board_column",
            ),
        ]
        ordering = ("board_id", "name", "column_id")

    def __str__(self) -> str:
        return f"Board {self.board_id} | {self.name} ({self.column_id})"


class KanbanizeLaneCache(models.Model):
    board_id = models.PositiveIntegerField(db_index=True)
    lane_id = models.PositiveIntegerField()
    workflow_id = models.PositiveIntegerField(null=True, blank=True, db_index=True)
    name = models.CharField(max_length=255, db_index=True)
    raw_payload = models.JSONField(default=dict, blank=True)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Lane Kanbanize"
        verbose_name_plural = "Lanes Kanbanize"
        constraints = [
            models.UniqueConstraint(
                fields=("board_id", "lane_id"),
                name="uniq_kanbanize_lane_board_lane",
            ),
        ]
        ordering = ("board_id", "name", "lane_id")

    def __str__(self) -> str:
        return f"Board {self.board_id} | {self.name} ({self.lane_id})"


class KanbanizeAlertAudit(models.Model):
    ALERT_OVERDUE_RETURN = "OVERDUE_RETURN"
    ALERT_TYPE_CHOICES = (
        (ALERT_OVERDUE_RETURN, "Devolucao pendente ha mais de 7 dias"),
    )

    alert_type = models.CharField(max_length=40, choices=ALERT_TYPE_CHOICES)
    board_id = models.PositiveIntegerField(db_index=True)
    card_id = models.PositiveIntegerField(db_index=True)
    workflow_id = models.PositiveIntegerField(null=True, blank=True)
    column_id = models.PositiveIntegerField(null=True, blank=True)
    card_title = models.CharField(max_length=255, blank=True)
    current_position_since = models.DateTimeField()
    days_in_column = models.PositiveIntegerField(default=0)
    payload = models.JSONField(default=dict, blank=True)
    notified_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Auditoria de alerta Kanbanize"
        verbose_name_plural = "Auditorias de alerta Kanbanize"
        constraints = [
            models.UniqueConstraint(
                fields=("alert_type", "card_id", "current_position_since"),
                name="uniq_kanbanize_alert_card_position",
            ),
        ]
        ordering = ("-notified_at",)

    def __str__(self) -> str:
        return f"{self.alert_type} | Card {self.card_id}"


class KanbanizeAlertState(models.Model):
    alert_type = models.CharField(max_length=40, choices=KanbanizeAlertAudit.ALERT_TYPE_CHOICES)
    board_id = models.PositiveIntegerField(db_index=True)
    card_id = models.PositiveIntegerField(db_index=True)
    workflow_id = models.PositiveIntegerField(null=True, blank=True)
    column_id = models.PositiveIntegerField(null=True, blank=True)
    card_title = models.CharField(max_length=255, blank=True)
    current_position_since = models.DateTimeField()
    days_in_column = models.PositiveIntegerField(default=0)
    last_notified_at = models.DateTimeField(null=True, blank=True)
    next_notification_at = models.DateTimeField(null=True, blank=True)
    snoozed_until = models.DateTimeField(null=True, blank=True)
    payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Estado de alerta Kanbanize"
        verbose_name_plural = "Estados de alerta Kanbanize"
        constraints = [
            models.UniqueConstraint(
                fields=("alert_type", "card_id"),
                name="uniq_kanbanize_alert_state_card",
            ),
        ]
        ordering = ("-updated_at",)

    def __str__(self) -> str:
        return f"{self.alert_type} | Card {self.card_id}"
