from __future__ import annotations

import uuid

from django import forms

from apps.core.models import OperationalSettings
from apps.core.ninja_credentials import NinjaCredentialStore


class OperationalSettingsAdminForm(forms.ModelForm):
    ninja_client_id = forms.CharField(
        label="Client ID NinjaOne",
        required=False,
        help_text="Nao sera salvo em texto puro no banco.",
    )
    ninja_client_secret = forms.CharField(
        label="Client Secret NinjaOne",
        required=False,
        widget=forms.PasswordInput(render_value=False),
        help_text="Nao sera salvo em texto puro no banco.",
    )

    class Meta:
        model = OperationalSettings
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.credential_store = NinjaCredentialStore()

    def clean(self):
        cleaned_data = super().clean()
        client_id = (cleaned_data.get("ninja_client_id") or "").strip()
        client_secret = cleaned_data.get("ninja_client_secret") or ""
        base_url = (cleaned_data.get("ninja_base_url") or "").strip()
        has_existing = bool(self.instance.pk and self.instance.ninja_credential_key)

        if client_id and not client_secret:
            self.add_error("ninja_client_secret", "Informe o client secret junto com o client ID.")
        if client_secret and not client_id:
            self.add_error("ninja_client_id", "Informe o client ID junto com o client secret.")
        if base_url and not has_existing and (not client_id or not client_secret):
            raise forms.ValidationError(
                "Cadastre client ID e client secret na primeira configuracao do NinjaOne."
            )
        return cleaned_data

    def save(self, commit=True):
        instance = super().save(commit=False)
        client_id = (self.cleaned_data.get("ninja_client_id") or "").strip()
        client_secret = self.cleaned_data.get("ninja_client_secret") or ""

        if not instance.ninja_credential_key:
            instance.ninja_credential_key = f"ninjaone-{uuid.uuid4().hex}"

        if commit:
            instance.save()

        if client_id and client_secret:
            self.credential_store.save(
                credential_key=instance.ninja_credential_key,
                client_id=client_id,
                client_secret=client_secret,
            )

        return instance
