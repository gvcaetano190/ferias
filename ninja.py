from __future__ import annotations

import argparse
import os
import sys
from urllib.parse import quote

import django
import requests


os.environ.setdefault("DJANGO_SETTINGS_MODULE", "project.settings")
django.setup()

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


def carregar_configuracao_ninja():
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


def buscar_devices_por_pessoa(base_url: str, nome_pessoa: str, token: str, limit: int = 20) -> list[dict]:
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


def consultar_pessoa(nome_pessoa: str) -> list[dict]:
    config = carregar_configuracao_ninja()
    token = obter_token(
        base_url=config["base_url"],
        client_id=config["client_id"],
        client_secret=config["client_secret"],
    )
    devices = buscar_devices_por_pessoa(config["base_url"], nome_pessoa, token)
    devices = filtrar_devices_por_match_attr(devices, nome_pessoa)

    if not devices:
        print(f"Nenhum device encontrado para: {nome_pessoa}")
        return []

    resultados = []
    for device in devices:
        device_id = device.get("id")
        display_name = device.get("displayName", "")
        node_class = device.get("nodeClass", "")
        termo = ""

        if device_id:
            custom_fields = buscar_custom_fields_device(config["base_url"], device_id, token)
            termo = extrair_termo(custom_fields)

        resultados.append(
            {
                "id": device_id,
                "displayName": display_name,
                "nodeClass": node_class,
                "matchAttrValue": device.get("matchAttrValue", ""),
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


def main():
    parser = argparse.ArgumentParser(description="Consulta devices e termo no NinjaOne.")
    parser.add_argument("nome", nargs="?", help="Nome da pessoa para buscar")
    args = parser.parse_args()

    nome = (args.nome or "").strip()
    if not nome:
        nome = input("Digite o nome da pessoa: ").strip()

    if not nome:
        print("Nome nao informado.")
        sys.exit(1)

    dados = consultar_pessoa(nome)
    print("\nResultado:")
    print("-" * 40)

    for item in dados:
        print(f"Hostname: {item['displayName'] or '-'}")
        print(f"Tipo: {traduzir_tipo(item['nodeClass'])}")
        print(f"Funcionario(a): {item['matchAttrValue'] or '-'}")
        print(f"termo: {item['termo'] or 'Sem termo cadastrado'}")
        print("-" * 40)


if __name__ == "__main__":
    main()
