from __future__ import annotations

from collections.abc import Iterable
from urllib.parse import quote

import requests

from apps.core.models import OperationalSettings
from apps.core.ninja_credentials import NinjaCredentialStore


POSSIVEIS_CAMPOS_TERMO = [
    "termo",
    "Termo",
    "TERMO",
    "termoDeUso",
    "termoUso",
    "termoUsoAssinado",
    "termoUsoAssinadoLink",
]


def normalizar_texto(valor: str) -> str:
    return " ".join((valor or "").strip().lower().split())


def carregar_configuracao_ninja() -> dict[str, str]:
    settings_obj = OperationalSettings.get_solo()
    base_url = (settings_obj.ninja_base_url or "").strip() or "https://app.ninjarmm.com"
    credential_key = (settings_obj.ninja_credential_key or "").strip()
    if not credential_key:
        raise RuntimeError(
            "Credencial do NinjaOne nao configurada no admin. "
            "Acesse Admin > Configuracao operacional e preencha o Client ID/Secret."
        )

    credentials = NinjaCredentialStore().load(credential_key=credential_key)
    if not credentials or not credentials.client_id or not credentials.client_secret:
        raise RuntimeError(
            "Client ID/Secret do NinjaOne nao encontrados no cofre. "
            "Regrave os campos no admin."
        )

    return {
        "base_url": base_url.rstrip("/"),
        "client_id": credentials.client_id,
        "client_secret": credentials.client_secret,
    }


def obter_token(base_url: str, client_id: str, client_secret: str) -> str:
    url = f"{base_url}/oauth/token"
    payload = {
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
        "scope": "monitoring management",
    }

    response = requests.post(url, data=payload, timeout=30)
    if not response.ok:
        raise RuntimeError(
            f"Erro ao obter token. Status: {response.status_code} | Resposta: {response.text}"
        )

    data = response.json()
    token = data.get("access_token")
    if not token:
        raise RuntimeError(f"Token nao retornado pelo Ninja. Resposta: {data}")
    return token


def buscar_devices_por_pessoa(
    base_url: str,
    nome_pessoa: str,
    token: str,
    limit: int = 20,
) -> list[dict]:
    query = quote(nome_pessoa)
    url = f"{base_url}/api/v2/devices/search?q={query}&limit={limit}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }

    response = requests.get(url, headers=headers, timeout=30)
    if not response.ok:
        raise RuntimeError(
            f"Erro ao buscar devices. Status: {response.status_code} | Resposta: {response.text}"
        )

    data = response.json()
    if isinstance(data, dict) and "devices" in data:
        return data["devices"]
    if isinstance(data, list):
        return data
    return []


def buscar_end_users(base_url: str, token: str) -> list[dict]:
    url = f"{base_url}/api/v2/user/end-users"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }

    response = requests.get(url, headers=headers, timeout=30)
    if not response.ok:
        raise RuntimeError(
            f"Erro ao buscar end users. Status: {response.status_code} | Resposta: {response.text}"
        )

    data = response.json()
    return data if isinstance(data, list) else []


def filtrar_devices_por_match_attr(devices: list[dict], nome_pessoa: str) -> list[dict]:
    alvo = normalizar_texto(nome_pessoa)
    if not alvo:
        return devices

    exatos = []
    parciais = []

    for device in devices:
        match_attr_value = normalizar_texto(str(device.get("matchAttrValue") or ""))
        if not match_attr_value:
            continue
        if match_attr_value == alvo:
            exatos.append(device)
        elif alvo in match_attr_value:
            parciais.append(device)

    if exatos:
        return exatos
    if parciais:
        return parciais
    return devices


def buscar_custom_fields_device(base_url: str, device_id: str | int, token: str):
    url = f"{base_url}/api/v2/device/{device_id}/custom-fields"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }

    response = requests.get(url, headers=headers, timeout=30)
    if not response.ok:
        raise RuntimeError(
            f"Erro ao buscar custom fields do device {device_id}. "
            f"Status: {response.status_code} | Resposta: {response.text}"
        )
    return response.json()


def buscar_detalhes_device(base_url: str, device_id: str | int, token: str) -> dict:
    url = f"{base_url}/api/v2/device/{device_id}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }

    response = requests.get(url, headers=headers, timeout=30)
    if not response.ok:
        raise RuntimeError(
            f"Erro ao buscar detalhes do device {device_id}. "
            f"Status: {response.status_code} | Resposta: {response.text}"
        )
    return response.json()


def _variacoes_identificador(valor: str) -> set[str]:
    bruto = (valor or "").strip()
    if not bruto:
        return set()

    normalizado = normalizar_texto(bruto)
    variacoes = {normalizado}

    if "@" in bruto:
        local_part = bruto.split("@", 1)[0].strip()
        if local_part:
            variacoes.add(normalizar_texto(local_part))

    if "\\" in bruto:
        usuario = bruto.rsplit("\\", 1)[-1].strip()
        if usuario:
            variacoes.add(normalizar_texto(usuario))

    return {item for item in variacoes if item}


def _coletar_identificadores(identificadores: Iterable[str] | None) -> set[str]:
    resultado: set[str] = set()
    for valor in identificadores or []:
        resultado.update(_variacoes_identificador(str(valor or "")))
    return resultado


def _nome_completo_end_user(end_user: dict) -> str:
    primeiro = (end_user.get("firstName") or "").strip()
    ultimo = (end_user.get("lastName") or "").strip()
    return " ".join(item for item in [primeiro, ultimo] if item).strip()


def _valor_device_corresponde(valor: str, identificadores: set[str]) -> bool:
    if not valor or not identificadores:
        return False

    for variacao in _variacoes_identificador(valor):
        if variacao in identificadores:
            return True
    return False


def device_pertence_ao_usuario(device: dict, detalhes: dict, identificadores: set[str]) -> bool:
    if not identificadores:
        return True

    campos_resumo = [
        "assignedUser",
        "assignedUserName",
        "assignedUserEmail",
        "user",
        "username",
        "owner",
        "ownerName",
        "ownerEmail",
        "matchAttrValue",
    ]
    for campo in campos_resumo:
        if _valor_device_corresponde(str(device.get(campo) or ""), identificadores):
            return True

    campos_detalhe = [
        "assignedUser",
        "assignedUserName",
        "assignedUserEmail",
        "assignedUserPrincipalName",
        "lastLoggedInUser",
        "user",
        "username",
        "owner",
        "ownerName",
        "ownerEmail",
    ]
    for campo in campos_detalhe:
        if _valor_device_corresponde(str(detalhes.get(campo) or ""), identificadores):
            return True

    return False


def localizar_end_user(end_users: list[dict], identificadores: set[str]) -> dict | None:
    if not identificadores:
        return None

    for end_user in end_users:
        candidatos = {
            *_variacoes_identificador(end_user.get("email") or ""),
            *_variacoes_identificador(_nome_completo_end_user(end_user)),
        }
        if candidatos & identificadores:
            return end_user

    return None


def normalizar_valor_custom_field(valor) -> str:
    if isinstance(valor, dict):
        for chave in ["value", "text", "content", "url"]:
            if valor.get(chave):
                return str(valor.get(chave))
        return str(valor)
    if isinstance(valor, list):
        return ", ".join(str(v) for v in valor)
    return str(valor)


def extrair_termo(custom_fields) -> str:
    if not custom_fields:
        return ""

    if isinstance(custom_fields, dict):
        for campo in POSSIVEIS_CAMPOS_TERMO:
            valor = custom_fields.get(campo)
            if valor:
                return normalizar_valor_custom_field(valor)

        for chave, valor in custom_fields.items():
            if "termo" in str(chave).lower() and valor:
                return normalizar_valor_custom_field(valor)

    if isinstance(custom_fields, list):
        for item in custom_fields:
            if not isinstance(item, dict):
                continue

            nome = (
                item.get("name")
                or item.get("label")
                or item.get("fieldName")
                or item.get("displayName")
                or ""
            )
            valor = (
                item.get("value")
                or item.get("text")
                or item.get("content")
                or item.get("fieldValue")
                or ""
            )
            if "termo" in str(nome).lower() and valor:
                return normalizar_valor_custom_field(valor)

    return ""


def consultar_pessoa(nome_pessoa: str, identificadores: Iterable[str] | None = None) -> list[dict]:
    config = carregar_configuracao_ninja()
    token = obter_token(
        base_url=config["base_url"],
        client_id=config["client_id"],
        client_secret=config["client_secret"],
    )
    identificadores_normalizados = _coletar_identificadores(identificadores)
    devices: list[dict] = []

    end_users = buscar_end_users(config["base_url"], token)
    end_user = localizar_end_user(end_users, identificadores_normalizados)
    if end_user is not None:
        for device_id in end_user.get("assignedDeviceIds") or []:
            detalhes = buscar_detalhes_device(config["base_url"], device_id, token)
            devices.append(
                {
                    "id": detalhes.get("id"),
                    "displayName": detalhes.get("displayName") or detalhes.get("systemName", ""),
                    "nodeClass": detalhes.get("nodeClass", ""),
                    "matchAttrValue": "",
                    "_detalhes": detalhes,
                }
            )
    else:
        devices = buscar_devices_por_pessoa(config["base_url"], nome_pessoa, token)
        devices = filtrar_devices_por_match_attr(devices, nome_pessoa)

    resultados = []
    for device in devices:
        device_id = device.get("id")
        display_name = device.get("displayName", "")
        node_class = device.get("nodeClass", "")
        termo = ""
        detalhes = device.get("_detalhes") or {}

        if device_id:
            if not detalhes:
                detalhes = buscar_detalhes_device(config["base_url"], device_id, token)
            if not end_user and identificadores_normalizados:
                if not device_pertence_ao_usuario(
                    device,
                    detalhes,
                    identificadores_normalizados,
                ):
                    continue
            custom_fields = buscar_custom_fields_device(config["base_url"], device_id, token)
            termo = extrair_termo(custom_fields)

        resultados.append(
            {
                "id": device_id,
                "displayName": display_name,
                "nodeClass": node_class,
                "matchAttrValue": device.get("matchAttrValue", ""),
                "lastLoggedInUser": detalhes.get("lastLoggedInUser", ""),
                "termo": termo,
            }
        )

    return resultados


def traduzir_tipo(node_class: str) -> str:
    value = (node_class or "").strip().upper()
    if value == "WINDOWS_WORKSTATION":
        return "Windows"
    if value == "WINDOWS_SERVER":
        return "Windows Server"
    if value == "ANDROID":
        return "Android"
    if value == "MAC":
        return "Mac"
    return node_class or "-"
