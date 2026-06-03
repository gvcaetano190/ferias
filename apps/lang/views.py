from __future__ import annotations

from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.conf import settings
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone

from apps.lang.document_ingestion import DocumentIngestionService
from apps.lang.models import LangExecutionRun, LangInboundMessage, LangKnowledgeDocument, LangSessionState
from apps.lang.retry_policy import LangRetryPolicy
from apps.lang.studio_service import LangStudioService


import json
import logging
from django.core.exceptions import RequestDataTooBig
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt

logger = logging.getLogger(__name__)

def _allowed_group_ids() -> set[str]:
    raw_value = (getattr(settings, "BOT_ALLOWED_GROUP", "") or "").strip()
    return {item.strip() for item in raw_value.split(",") if item.strip()}


def _extract_whatsapp_text(message_content: dict) -> str:
    text = (
        message_content.get("conversation")
        or message_content.get("extendedTextMessage", {}).get("text", "")
    )
    if text:
        return text
    for key in ("imageMessage", "videoMessage", "documentMessage"):
        item = message_content.get(key)
        if isinstance(item, dict) and item.get("caption"):
            return str(item.get("caption") or "")
    return ""


def _looks_like_bot_echo(text: str) -> bool:
    normalized = text or ""
    if "⏱" in normalized and "tokens" in normalized and "t/s" in normalized:
        return True
    bot_prefixes = (
        "Encontrei mais de um colaborador parecido",
        "👤 ",
        "🧾 Totvs -",
        "🖥️ Ninja -",
        "Ação não permitida:",
        "Acao nao permitida:",
        "Termo ",
        "Comodato de Equipamentos -",
        "Olá! Bom dia.",
        "Olá! Boa tarde.",
        "Olá! Boa noite.",
        "⏳ Gerando dashboard",
        "🔄 Iniciando sincronização",
        "Ocorreu um erro ao processar.",
        "Erro ao processar mensagem",
    )
    return normalized.startswith(bot_prefixes)


def _studio_filters(request) -> dict[str, str]:
    return {
        "status": request.GET.get("status", ""),
        "route": request.GET.get("route", ""),
        "tool": request.GET.get("tool", ""),
        "q": request.GET.get("q", ""),
    }


@csrf_exempt
def whatsapp_webhook(request):
    if request.method != "POST":
        return JsonResponse({"status": "invalid method"}, status=405)

    try:
        payload = json.loads(request.body)
        with open("last_webhook.json", "w") as f:
            json.dump(payload, f, indent=2)
    except RequestDataTooBig:
        logger.warning(
            "Webhook WhatsApp rejeitado por tamanho de payload acima do limite configurado.",
            extra={"content_length": request.META.get("CONTENT_LENGTH", "")},
        )
        return JsonResponse({"status": "payload too large"}, status=413)
    except json.JSONDecodeError:
        return JsonResponse({"status": "invalid payload"}, status=400)

    event = payload.get("event")
    if event not in ("messages.upsert", "message.received"):
        return JsonResponse({"status": "ignored", "reason": f"event {event} not handled"})

    data = payload.get("data", {})
    
    # Evolution API as vezes manda os dados como lista (ex: array de messages)
    if isinstance(data, list):
        data = data[0] if data else {}
        
    key = data.get("key", {})

    if key.get("fromMe"):
        return JsonResponse({"status": "ignored", "reason": "fromMe"})

    remote_jid = key.get("remoteJid", "")
    if "status@broadcast" in remote_jid:
        return JsonResponse({"status": "ignored", "reason": "broadcast"})

    allowed_groups = _allowed_group_ids()
    if allowed_groups and remote_jid not in allowed_groups:
        return JsonResponse({"status": "ignored", "reason": "group not allowed"})

    reply_to = remote_jid
    external_message_id = key.get("id")
    participant = key.get("participant") or reply_to
    sender_name = data.get("pushName", "")

    message_content = data.get("message", {})
    text = _extract_whatsapp_text(message_content)

    if not text or not reply_to:
        return JsonResponse({"status": "ignored", "reason": "no text or reply_to"})

    if _looks_like_bot_echo(text):
        return JsonResponse({"status": "ignored", "reason": "bot echo"})

    user_key = participant
    session_key = reply_to

    from apps.lang.whatsapp_service import LangWhatsappService
    service = LangWhatsappService()
    
    service.handle(
        reply_to=reply_to,
        text=text,
        user_key=user_key,
        session_key=session_key,
        sender_name=sender_name,
        external_message_id=external_message_id
    )

    return JsonResponse({"status": "enqueued"})



@login_required
def studio(request):
    context = LangStudioService().dashboard_context(filters=_studio_filters(request))
    context["live_querystring"] = request.GET.urlencode()
    return render(request, "lang/studio.html", context)


@login_required
def studio_live(request):
    context = LangStudioService().dashboard_context(filters=_studio_filters(request))
    context["live_querystring"] = request.GET.urlencode()
    return render(request, "lang/partials/studio_live.html", context)


@login_required
def message_details(request, message_id):
    message = get_object_or_404(LangInboundMessage, id=message_id)
    runs = message.execution_runs.all().order_by("-started_at")
    audits = message.tool_audits.all().order_by("-created_at")
    studio_service = LangStudioService()
    
    context = {
        "message": message,
        "runs": runs,
        "timeline_runs": studio_service.message_timeline(message),
        "audits": audits,
        "error_kind": LangRetryPolicy.classify_error(message.error_message),
        "can_retry": LangRetryPolicy.can_retry(message),
        "can_cancel": LangRetryPolicy.can_cancel(message),
    }
    return render(request, "lang/message_details.html", context)


@login_required
def message_retry(request, message_id):
    message = get_object_or_404(LangInboundMessage, id=message_id)
    if request.method == "POST":
        if message.channel == "whatsapp":
            from apps.lang.whatsapp_service import LangWhatsappService

            reply_to = (message.metadata_json or {}).get("reply_to") or message.session_key
            replay = LangWhatsappService().handle(
                reply_to=reply_to,
                text=message.input_text,
                user_key=message.user_key,
                session_key=message.session_key,
                sender_name=message.sender_name,
                external_message_id=f"{message.external_message_id or message.id}-retry-{timezone.now().strftime('%H%M%S')}",
            )
            messages.success(request, "Mensagem reenfileirada e reprocessada pelo canal WhatsApp.")
            if replay is not None:
                return redirect("lang:studio_message_details", message_id=replay.id)
        else:
            message.status = LangInboundMessage.STATUS_PENDING
            message.error_message = ""
            message.updated_at = timezone.now()
            message.save(update_fields=["status", "error_message", "updated_at"])
            messages.success(request, "Mensagem reenfileirada com sucesso!")
    return redirect("lang:studio_message_details", message_id=message.id)


@login_required
def message_cancel(request, message_id):
    message = get_object_or_404(LangInboundMessage, id=message_id)
    if request.method == "POST":
        if not LangRetryPolicy.can_cancel(message):
            messages.warning(request, "Somente mensagens pendentes, em processamento ou aguardando confirmação podem ser canceladas.")
            return redirect("lang:studio_message_details", message_id=message.id)

        now = timezone.now()
        message.status = LangInboundMessage.STATUS_CANCELLED
        message.error_message = "Cancelada manualmente pelo painel."
        message.processed_at = now
        message.updated_at = now
        message.save(update_fields=["status", "error_message", "processed_at", "updated_at"])
        message.execution_runs.filter(
            status__in=[
                LangExecutionRun.STATUS_STARTED,
                LangExecutionRun.STATUS_WAITING_CONFIRMATION,
            ]
        ).update(
            status=LangExecutionRun.STATUS_FAILED,
            error_message="Cancelada manualmente pelo painel.",
            finished_at=now,
        )
        # Limpa estados de sessao pendentes vinculados ao mesmo user/session
        LangSessionState.objects.filter(
            user_key=message.user_key,
            session_key=message.session_key,
            is_active=True,
        ).update(is_active=False)
        messages.success(request, "Mensagem cancelada.")
    return redirect("lang:studio_message_details", message_id=message.id)


@login_required
def clear_pending_sessions(request):
    """Limpa todos os estados de sessao ativos (pendencias fantasma)."""
    if request.method == "POST":
        count = LangSessionState.objects.filter(is_active=True).count()
        LangSessionState.objects.filter(is_active=True).update(is_active=False)
        # Se chamado via HTMX, retorna o partial atualizado
        if request.headers.get("HX-Request"):
            context = LangStudioService().dashboard_context()
            context["live_querystring"] = ""
            return render(request, "lang/partials/studio_live.html", context)
        messages.success(request, f"{count} pendência(s) de sessão limpas com sucesso.")
    return redirect("lang:studio")


@csrf_exempt
def docusign_auth_entry(request, token: str):
    from apps.docusign.services import DocuSignAuthSessionManager

    manager = DocuSignAuthSessionManager()
    try:
        auth_session_id = manager.resolve_token(token)
    except ValueError as exc:
        return HttpResponseBadRequest(str(exc))

    manager.ensure_browser_session(auth_session_id)
    return HttpResponse(
        (
            "<h1>Login do DocuSign iniciado</h1>"
            "<p>Uma janela do navegador foi aberta nesta maquina para voce concluir o login.</p>"
            "<p>Depois de terminar, volte ao WhatsApp e responda <strong>Feito</strong>.</p>"
        )
    )


@login_required
def studio_document_reprocess(request, document_id):
    document = get_object_or_404(LangKnowledgeDocument, id=document_id)
    if request.method == "POST":
        try:
            document = DocumentIngestionService().reprocess_document(document)
            messages.success(
                request,
                f"Documento '{document.title}' reprocessado com {document.chunk_count} chunk(s).",
            )
        except Exception as exc:
            messages.error(request, f"Erro ao reprocessar documento: {exc}")
    return redirect("lang:studio")


@login_required
def studio_rag_upload(request):
    if request.method == "POST":
        try:
            raw_text = request.POST.get("raw_text", "").strip()
            source_name = request.POST.get("source_name", "").strip() or "manual_text"
            uploader = request.user.username if request.user.is_authenticated else "studio"
            ingestion = DocumentIngestionService()
            document = None

            if raw_text:
                document = ingestion.create_from_text(
                    raw_text=raw_text,
                    source_name=source_name,
                    uploaded_by=uploader,
                )
            elif "rag_file" in request.FILES:
                file_obj = request.FILES["rag_file"]
                document = ingestion.create_from_upload(
                    file_obj=file_obj,
                    original_name=file_obj.name,
                    source_name=source_name,
                    uploaded_by=uploader,
                )

            if document is not None:
                messages.success(
                    request,
                    f"Upload concluído! '{document.title}' foi processado com {document.chunk_count} chunk(s) e entrou na base oficial do agente.",
                )
            else:
                messages.warning(request, "Nenhum texto válido encontrado para enviar à memória.")
                
        except Exception as exc:
            messages.error(request, f"Erro ao processar arquivo: {exc}")
            
    return redirect("lang:studio")
