from django.urls import path

from apps.lang.views import (
    studio,
    studio_document_reprocess,
    studio_live,
    message_details,
    message_retry,
    message_cancel,
    clear_pending_sessions,
    studio_rag_upload,
    docusign_auth_entry,
)


urlpatterns = [
    path("studio/", studio, name="studio"),
    path("studio/live/", studio_live, name="studio_live"),
    path("studio/rag/upload/", studio_rag_upload, name="studio_rag_upload"),
    path("studio/message/<int:message_id>/", message_details, name="studio_message_details"),
    path("studio/message/<int:message_id>/retry/", message_retry, name="studio_message_retry"),
    path("studio/message/<int:message_id>/cancel/", message_cancel, name="studio_message_cancel"),
    path("studio/document/<int:document_id>/reprocess/", studio_document_reprocess, name="studio_document_reprocess"),
    path("studio/sessions/clear/", clear_pending_sessions, name="studio_clear_sessions"),
    path("docusign/auth/<str:token>/", docusign_auth_entry, name="docusign_auth_entry"),
]
