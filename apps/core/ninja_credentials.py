from __future__ import annotations

import json
from dataclasses import dataclass

try:
    import keyring
except ImportError:  # pragma: no cover
    keyring = None


KEYRING_SERVICE_NAME = "controle-ferias/ninjaone"


@dataclass
class NinjaCredential:
    client_id: str
    client_secret: str


class NinjaCredentialStore:
    def __init__(self, service_name: str = KEYRING_SERVICE_NAME):
        self.service_name = service_name

    def save(self, *, credential_key: str, client_id: str, client_secret: str) -> None:
        self._ensure_backend()
        payload = json.dumps(
            {
                "client_id": client_id,
                "client_secret": client_secret,
            },
            ensure_ascii=False,
        )
        keyring.set_password(self.service_name, credential_key, payload)

    def load(self, *, credential_key: str) -> NinjaCredential | None:
        self._ensure_backend()
        payload = keyring.get_password(self.service_name, credential_key)
        if not payload:
            return None
        data = json.loads(payload)
        return NinjaCredential(
            client_id=str(data.get("client_id") or ""),
            client_secret=str(data.get("client_secret") or ""),
        )

    def exists(self, *, credential_key: str) -> bool:
        return self.load(credential_key=credential_key) is not None

    def _ensure_backend(self) -> None:
        if keyring is None:
            raise RuntimeError(
                "Biblioteca 'keyring' nao instalada. Instale a dependencia para usar o cofre seguro."
            )
