from __future__ import annotations

from django.db import models


class LangMemory(models.Model):
    TYPE_SEMANTIC = "semantic"
    TYPE_EPISODIC = "episodic"
    TYPE_PROCEDURAL = "procedural"
    TYPE_PREFERENCE = "preference"
    MEMORY_TYPE_CHOICES = (
        (TYPE_SEMANTIC, "Semantica"),
        (TYPE_EPISODIC, "Episodica"),
        (TYPE_PROCEDURAL, "Procedural"),
        (TYPE_PREFERENCE, "Preferencia"),
    )

    user_key = models.CharField(max_length=255, db_index=True)
    session_key = models.CharField(max_length=255, blank=True, default="", db_index=True)
    memory_type = models.CharField(
        max_length=40,
        choices=MEMORY_TYPE_CHOICES,
        default=TYPE_SEMANTIC,
        db_index=True,
    )
    category = models.CharField(max_length=100, db_index=True)
    content = models.TextField()
    normalized_content = models.TextField(blank=True, default="")
    importance = models.PositiveSmallIntegerField(default=3)
    confidence = models.FloatField(default=1.0)
    source_message = models.TextField(blank=True, default="")
    metadata_json = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    last_accessed_at = models.DateTimeField(null=True, blank=True)
    access_count = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "lang_memories"
        ordering = ["-importance", "-confidence", "-updated_at"]

    def __str__(self) -> str:
        return f"{self.user_key}:{self.category}"


class LangConversationLog(models.Model):
    user_key = models.CharField(max_length=255, db_index=True)
    session_key = models.CharField(max_length=255, blank=True, default="", db_index=True)
    input_text = models.TextField()
    retrieved_memories_json = models.JSONField(default=list, blank=True)
    retrieved_docs_json = models.JSONField(default=list, blank=True)
    model_response_json = models.JSONField(default=dict, blank=True)
    tool_calls_json = models.JSONField(default=list, blank=True)
    final_answer = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "lang_conversation_logs"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.user_key}:{self.created_at.isoformat()}"


class LangSessionState(models.Model):
    user_key = models.CharField(max_length=255, db_index=True)
    session_key = models.CharField(max_length=255, blank=True, default="", db_index=True)
    pending_tool = models.CharField(max_length=100, blank=True, default="")
    pending_arguments_json = models.JSONField(default=dict, blank=True)
    pending_candidates_json = models.JSONField(default=list, blank=True)
    prompt_text = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "lang_session_states"
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        return f"{self.user_key}:{self.session_key or '-'}:{self.pending_tool}"


class LangKnowledgeChunk(models.Model):
    source = models.CharField(max_length=500, db_index=True)
    title = models.CharField(max_length=255, blank=True, default="", db_index=True)
    text = models.TextField()
    source_type = models.CharField(max_length=80, blank=True, default="", db_index=True)
    tags_json = models.JSONField(default=list, blank=True)
    checksum = models.CharField(max_length=64, unique=True, db_index=True)
    chunk_index = models.PositiveIntegerField(default=0)
    embedding_model = models.CharField(max_length=255, blank=True, default="")
    embedding_json = models.JSONField(default=list, blank=True)
    metadata_json = models.JSONField(default=dict, blank=True)
    source_updated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "lang_knowledge_chunks"
        ordering = ["source", "chunk_index"]

    def __str__(self) -> str:
        return f"{self.source}:{self.chunk_index}"


class LangKnowledgeDocument(models.Model):
    STATUS_PENDING = "PENDING"
    STATUS_PROCESSING = "PROCESSING"
    STATUS_READY = "READY"
    STATUS_FAILED = "FAILED"
    STATUS_CHOICES = (
        (STATUS_PENDING, "Pendente"),
        (STATUS_PROCESSING, "Processando"),
        (STATUS_READY, "Pronto"),
        (STATUS_FAILED, "Falhou"),
    )

    title = models.CharField(max_length=255, db_index=True)
    source_name = models.CharField(max_length=255, blank=True, default="", db_index=True)
    raw_file_path = models.CharField(max_length=500, blank=True, default="")
    normalized_source_path = models.CharField(max_length=500, blank=True, default="")
    source_type = models.CharField(max_length=80, blank=True, default="", db_index=True)
    uploaded_by = models.CharField(max_length=255, blank=True, default="")
    checksum = models.CharField(max_length=64, blank=True, default="", db_index=True)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    chunk_count = models.PositiveIntegerField(default=0)
    tags_json = models.JSONField(default=list, blank=True)
    metadata_json = models.JSONField(default=dict, blank=True)
    error_message = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "lang_knowledge_documents"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.title}:{self.status}"


class LangInboundMessage(models.Model):
    STATUS_PENDING = "PENDING"
    STATUS_PROCESSING = "PROCESSING"
    STATUS_WAITING_CONFIRMATION = "WAITING_CONFIRMATION"
    STATUS_DONE = "DONE"
    STATUS_FAILED = "FAILED"
    STATUS_IGNORED = "IGNORED"
    STATUS_CANCELLED = "CANCELLED"
    STATUS_CHOICES = (
        (STATUS_PENDING, "Pendente"),
        (STATUS_PROCESSING, "Processando"),
        (STATUS_WAITING_CONFIRMATION, "Aguardando confirmacao"),
        (STATUS_DONE, "Concluida"),
        (STATUS_FAILED, "Falha"),
        (STATUS_IGNORED, "Ignorada"),
        (STATUS_CANCELLED, "Cancelada"),
    )

    channel = models.CharField(max_length=40, default="lang", db_index=True)
    external_message_id = models.CharField(max_length=255, blank=True, default="", db_index=True)
    user_key = models.CharField(max_length=255, db_index=True)
    session_key = models.CharField(max_length=255, blank=True, default="", db_index=True)
    sender_name = models.CharField(max_length=255, blank=True, default="")
    input_text = models.TextField()
    status = models.CharField(max_length=40, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    response_text = models.TextField(blank=True, default="")
    error_message = models.TextField(blank=True, default="")
    attempt_count = models.PositiveIntegerField(default=0)
    locked_at = models.DateTimeField(null=True, blank=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    metadata_json = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "lang_inbound_messages"
        ordering = ["status", "created_at"]

    def __str__(self) -> str:
        return f"{self.channel}:{self.user_key}:{self.status}"


class LangExecutionRun(models.Model):
    STATUS_STARTED = "STARTED"
    STATUS_COMPLETED = "COMPLETED"
    STATUS_WAITING_CONFIRMATION = "WAITING_CONFIRMATION"
    STATUS_FAILED = "FAILED"
    STATUS_CHOICES = (
        (STATUS_STARTED, "Iniciada"),
        (STATUS_COMPLETED, "Concluida"),
        (STATUS_WAITING_CONFIRMATION, "Aguardando confirmacao"),
        (STATUS_FAILED, "Falha"),
    )

    inbound_message = models.ForeignKey(
        LangInboundMessage,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="execution_runs",
    )
    user_key = models.CharField(max_length=255, db_index=True)
    session_key = models.CharField(max_length=255, blank=True, default="", db_index=True)
    status = models.CharField(max_length=40, choices=STATUS_CHOICES, default=STATUS_STARTED, db_index=True)
    route_name = models.CharField(max_length=100, blank=True, default="", db_index=True)
    tool_name = models.CharField(max_length=100, blank=True, default="", db_index=True)
    model_name = models.CharField(max_length=255, blank=True, default="")
    input_text = models.TextField(blank=True, default="")
    response_text = models.TextField(blank=True, default="")
    error_message = models.TextField(blank=True, default="")
    metrics_json = models.JSONField(default=dict, blank=True)
    started_at = models.DateTimeField(auto_now_add=True, db_index=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    duration_ms = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "lang_execution_runs"
        ordering = ["-started_at"]

    def __str__(self) -> str:
        return f"{self.user_key}:{self.route_name or '-'}:{self.status}"


class LangExecutionStep(models.Model):
    STATUS_STARTED = "STARTED"
    STATUS_COMPLETED = "COMPLETED"
    STATUS_FAILED = "FAILED"
    STATUS_CHOICES = (
        (STATUS_STARTED, "Iniciado"),
        (STATUS_COMPLETED, "Concluido"),
        (STATUS_FAILED, "Falhou"),
    )

    execution_run = models.ForeignKey(
        LangExecutionRun,
        on_delete=models.CASCADE,
        related_name="steps",
    )
    step_name = models.CharField(max_length=100, db_index=True)
    step_order = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=40, choices=STATUS_CHOICES, default=STATUS_STARTED, db_index=True)
    payload_json = models.JSONField(default=dict, blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    duration_ms = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "lang_execution_steps"
        ordering = ["execution_run_id", "step_order", "id"]

    def __str__(self) -> str:
        return f"{self.execution_run_id}:{self.step_name}:{self.status}"


class LangToolAudit(models.Model):
    inbound_message = models.ForeignKey(
        LangInboundMessage,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="tool_audits",
    )
    execution_run = models.ForeignKey(
        LangExecutionRun,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="tool_audits",
    )
    user_key = models.CharField(max_length=255, db_index=True)
    session_key = models.CharField(max_length=255, blank=True, default="", db_index=True)
    tool_name = models.CharField(max_length=100, db_index=True)
    action_name = models.CharField(max_length=100, blank=True, default="")
    requires_confirmation = models.BooleanField(default=False)
    confirmed = models.BooleanField(default=False)
    input_text = models.TextField(blank=True, default="")
    arguments_json = models.JSONField(default=dict, blank=True)
    result_json = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "lang_tool_audits"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.tool_name}:{self.user_key}:{self.created_at.isoformat()}"


class LangDatabaseChangeAudit(models.Model):
    ACTION_UPDATE = "UPDATE"
    ACTION_CREATE = "CREATE"
    ACTION_CHOICES = (
        (ACTION_UPDATE, "Atualizacao"),
        (ACTION_CREATE, "Criacao"),
    )

    user_key = models.CharField(max_length=255, db_index=True)
    session_key = models.CharField(max_length=255, blank=True, default="", db_index=True)
    tool_name = models.CharField(max_length=100, db_index=True)
    action = models.CharField(max_length=20, choices=ACTION_CHOICES, db_index=True)
    collaborator_id = models.IntegerField(null=True, blank=True, db_index=True)
    collaborator_name = models.CharField(max_length=255, blank=True, default="", db_index=True)
    field_name = models.CharField(max_length=100, blank=True, default="", db_index=True)
    old_value = models.TextField(blank=True, default="")
    new_value = models.TextField(blank=True, default="")
    arguments_json = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "lang_database_change_audits"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.action}:{self.collaborator_name}:{self.field_name or '-'}"
