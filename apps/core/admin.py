from django import forms
from django.contrib import admin, messages
from django.http import FileResponse, Http404, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse

from apps.core.db_admin import DatabaseAdminService
from apps.core.forms import OperationalSettingsAdminForm
from apps.core.models import OperationalSettings
from apps.scheduler.app_control import ApplicationControlService


class DatabaseRestoreAdminForm(forms.Form):
    backup_name = forms.CharField(required=False, widget=forms.HiddenInput())
    uploaded_backup = forms.FileField(required=False, help_text="Opcional: envie um arquivo .sqlite para restaurar.")

    def clean(self):
        cleaned = super().clean()
        backup_name = (cleaned.get("backup_name") or "").strip()
        uploaded_backup = cleaned.get("uploaded_backup")
        if not backup_name and not uploaded_backup:
            raise forms.ValidationError("Selecione um backup salvo ou envie um arquivo .sqlite.")
        if uploaded_backup:
            file_name = (uploaded_backup.name or "").lower()
            if not file_name.endswith(".sqlite"):
                self.add_error("uploaded_backup", "Envie somente arquivos com extensao .sqlite.")
        return cleaned


@admin.register(OperationalSettings)
class OperationalSettingsAdmin(admin.ModelAdmin):
    form = OperationalSettingsAdminForm
    fieldsets = (
        ("Configuracoes gerais", {"fields": ("company_name",)}),
        ("Aplicacao e servicos", {"fields": ("auto_start_scheduler_with_server",)}),
        ("Sincronizacao", {"fields": ("google_sheets_url", "sync_enabled", "cache_minutes", "allowed_systems")}),
        ("Active Directory", {"fields": ("ad_server", "ad_vpn_group")}),
        (
            "Kanbanize",
            {
                "fields": (
                    "kanbanize_base_url",
                    "kanbanize_api_key",
                    "kanbanize_board_id",
                    "kanbanize_checklist_contact",
                    "kanbanize_overdue_contact",
                    "kanbanize_person_name_field_id",
                )
            },
        ),
        (
            "NinjaOne",
            {
                "fields": (
                    "ninja_base_url",
                    "ninja_credential_key",
                    "ninja_client_id",
                    "ninja_client_secret",
                )
            },
        ),
        ("OneTimeSecret", {"fields": ("onetimesecret_enabled", "onetimesecret_email", "onetimesecret_api_key")}),
        ("Auditoria", {"fields": ("created_at", "updated_at")}),
    )
    readonly_fields = ("ninja_credential_key", "created_at", "updated_at")
    change_form_template = "admin/core/operationalsettings/change_form.html"

    def has_add_permission(self, request):
        return not OperationalSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "<path:object_id>/restart-application/",
                self.admin_site.admin_view(self.restart_application_view),
                name="core_operationalsettings_restart_application",
            ),
            path(
                "<path:object_id>/database-backups/",
                self.admin_site.admin_view(self.database_backups_view),
                name="core_operationalsettings_database_backups",
            ),
            path(
                "<path:object_id>/database-backups/download/<str:backup_name>/",
                self.admin_site.admin_view(self.download_backup_view),
                name="core_operationalsettings_database_backups_download",
            ),
        ]
        return custom_urls + urls

    def restart_application_view(self, request, object_id):
        settings = self.get_object(request, object_id)
        if settings is None:
            self.message_user(request, "Configuracao operacional nao encontrada.", level=messages.ERROR)
            return HttpResponseRedirect(reverse("admin:core_operationalsettings_changelist"))

        if request.method == "POST":
            ok, message = ApplicationControlService().restart_web_application()
            self.message_user(
                request,
                message,
                level=messages.SUCCESS if ok else messages.ERROR,
            )
            return HttpResponseRedirect(
                reverse("admin:core_operationalsettings_change", args=[settings.pk])
            )

        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "original": settings,
            "title": "Reiniciar aplicacao",
        }
        return TemplateResponse(
            request,
            "admin/core/operationalsettings/restart_application.html",
            context,
        )

    def database_backups_view(self, request, object_id):
        settings_obj = self.get_object(request, object_id)
        if settings_obj is None:
            self.message_user(request, "Configuracao operacional nao encontrada.", level=messages.ERROR)
            return HttpResponseRedirect(reverse("admin:core_operationalsettings_changelist"))

        backup_service = DatabaseAdminService()
        restore_form = DatabaseRestoreAdminForm()

        if request.method == "POST":
            action = request.POST.get("action")

            if action == "create_backup":
                backup_path = backup_service.create_backup()
                self.message_user(request, f"Backup criado com sucesso: {backup_path.name}", level=messages.SUCCESS)
                return HttpResponseRedirect(
                    reverse("admin:core_operationalsettings_database_backups", args=[settings_obj.pk])
                )

            if action == "restore_backup":
                restore_form = DatabaseRestoreAdminForm(request.POST, request.FILES)
                if restore_form.is_valid():
                    uploaded_backup = restore_form.cleaned_data.get("uploaded_backup")
                    backup_name = restore_form.cleaned_data.get("backup_name") or ""
                    if uploaded_backup:
                        source_path = backup_service.save_uploaded_backup(uploaded_backup)
                    else:
                        source_path = backup_service.find_backup(backup_name)
                        if source_path is None:
                            restore_form.add_error(None, "O backup selecionado nao foi encontrado.")
                            source_path = None

                    if source_path is not None:
                        safeguard = backup_service.restore_backup(source_path)
                        self.message_user(
                            request,
                            (
                                f"Restore concluido a partir de '{source_path.name}'. "
                                f"Backup automatico salvo em '{safeguard.name}'. "
                                "Reinicie a aplicacao web em seguida para recarregar tudo com seguranca."
                            ),
                            level=messages.SUCCESS,
                        )
                        return HttpResponseRedirect(
                            reverse("admin:core_operationalsettings_database_backups", args=[settings_obj.pk])
                        )

        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "original": settings_obj,
            "title": "Backup e restore do banco",
            "backup_dir": backup_service.backup_dir,
            "backups": backup_service.list_backups(),
            "restore_form": restore_form,
        }
        return TemplateResponse(
            request,
            "admin/core/operationalsettings/database_backups.html",
            context,
        )

    def download_backup_view(self, request, object_id, backup_name):
        settings_obj = self.get_object(request, object_id)
        if settings_obj is None:
            raise Http404("Configuracao operacional nao encontrada.")

        backup_service = DatabaseAdminService()
        backup_path = backup_service.find_backup(backup_name)
        if backup_path is None:
            raise Http404("Backup nao encontrado.")

        return FileResponse(
            backup_path.open("rb"),
            as_attachment=True,
            filename=backup_path.name,
        )
