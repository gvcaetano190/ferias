from __future__ import annotations

from django.contrib import admin

from apps.lang.models import (
    LangConversationLog,
    LangDatabaseChangeAudit,
    LangExecutionRun,
    LangExecutionStep,
    LangInboundMessage,
    LangKnowledgeDocument,
    LangKnowledgeChunk,
    LangMemory,
    LangSessionState,
    LangToolAudit,
)


@admin.register(LangMemory)
class LangMemoryAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user_key",
        "session_key",
        "category",
        "importance",
        "is_active",
        "updated_at",
    )
    list_filter = ("category", "is_active", "importance", "created_at", "updated_at")
    search_fields = ("user_key", "session_key", "content", "normalized_content", "source_message")
    readonly_fields = ("created_at", "updated_at", "last_accessed_at", "access_count")
    ordering = ("-updated_at", "-importance")


@admin.register(LangConversationLog)
class LangConversationLogAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user_key",
        "session_key",
        "short_input",
        "created_at",
    )
    list_filter = ("created_at",)
    search_fields = ("user_key", "session_key", "input_text", "final_answer")
    readonly_fields = (
        "user_key",
        "session_key",
        "input_text",
        "retrieved_memories_json",
        "retrieved_docs_json",
        "model_response_json",
        "tool_calls_json",
        "final_answer",
        "created_at",
    )
    ordering = ("-created_at",)

    def short_input(self, obj: LangConversationLog) -> str:
        value = (obj.input_text or "").strip()
        return value[:80] + ("..." if len(value) > 80 else "")

    short_input.short_description = "Pergunta"


@admin.register(LangSessionState)
class LangSessionStateAdmin(admin.ModelAdmin):
    list_display = ("id", "user_key", "session_key", "pending_tool", "is_active", "updated_at")
    list_filter = ("pending_tool", "is_active", "updated_at")
    search_fields = ("user_key", "session_key", "prompt_text")
    readonly_fields = ("created_at", "updated_at")


@admin.register(LangKnowledgeChunk)
class LangKnowledgeChunkAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "source", "source_type", "chunk_index", "is_active", "updated_at")
    list_filter = ("source_type", "is_active", "updated_at")
    search_fields = ("title", "source", "text")
    readonly_fields = ("created_at", "updated_at")


@admin.register(LangKnowledgeDocument)
class LangKnowledgeDocumentAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "source_type", "status", "chunk_count", "uploaded_by", "created_at")
    list_filter = ("status", "source_type", "is_active", "created_at")
    search_fields = ("title", "source_name", "raw_file_path", "normalized_source_path", "checksum")
    readonly_fields = ("created_at", "updated_at", "processed_at")


@admin.register(LangInboundMessage)
class LangInboundMessageAdmin(admin.ModelAdmin):
    list_display = ("id", "channel", "user_key", "session_key", "status", "attempt_count", "created_at")
    list_filter = ("channel", "status", "created_at", "updated_at")
    search_fields = ("user_key", "session_key", "input_text", "response_text", "external_message_id")
    readonly_fields = ("created_at", "updated_at", "locked_at", "processed_at")
    ordering = ("-created_at",)


@admin.register(LangExecutionRun)
class LangExecutionRunAdmin(admin.ModelAdmin):
    list_display = ("id", "user_key", "session_key", "route_name", "tool_name", "status", "started_at")
    list_filter = ("status", "route_name", "tool_name", "started_at")
    search_fields = ("user_key", "session_key", "input_text", "response_text", "error_message")
    readonly_fields = ("started_at", "finished_at", "duration_ms")
    ordering = ("-started_at",)


@admin.register(LangExecutionStep)
class LangExecutionStepAdmin(admin.ModelAdmin):
    list_display = ("id", "execution_run", "step_name", "step_order", "status", "started_at")
    list_filter = ("status", "step_name", "started_at")
    search_fields = ("step_name",)
    readonly_fields = ("started_at", "finished_at", "duration_ms")
    ordering = ("-started_at",)


@admin.register(LangToolAudit)
class LangToolAuditAdmin(admin.ModelAdmin):
    list_display = ("id", "tool_name", "user_key", "session_key", "requires_confirmation", "confirmed", "created_at")
    list_filter = ("tool_name", "requires_confirmation", "confirmed", "created_at")
    search_fields = ("tool_name", "user_key", "session_key", "input_text")
    readonly_fields = ("created_at",)
    ordering = ("-created_at",)


@admin.register(LangDatabaseChangeAudit)
class LangDatabaseChangeAuditAdmin(admin.ModelAdmin):
    list_display = ("id", "action", "collaborator_name", "field_name", "old_value", "new_value", "user_key", "created_at")
    list_filter = ("action", "tool_name", "field_name", "created_at")
    search_fields = ("collaborator_name", "field_name", "old_value", "new_value", "user_key", "session_key")
    readonly_fields = (
        "user_key",
        "session_key",
        "tool_name",
        "action",
        "collaborator_id",
        "collaborator_name",
        "field_name",
        "old_value",
        "new_value",
        "arguments_json",
        "created_at",
    )
    ordering = ("-created_at",)
