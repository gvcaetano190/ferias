from __future__ import annotations

import base64
import json
import platform
import shutil
import subprocess
from pathlib import Path


AD_DIR = Path(__file__).resolve().parent
DEFAULT_VPN_GROUP = "Printi_Acesso"


def bloquear_usuario_ad(usuario_ad: str) -> dict:
    return _run_powershell_script("bloquear_usuario.ps1", usuario_ad)


def desbloquear_usuario_ad(usuario_ad: str) -> dict:
    return _run_powershell_script("desbloquear_usuario.ps1", usuario_ad)


def consultar_usuario_ad(usuario_ad: str) -> dict:
    return _run_powershell_script("consultar_usuario.ps1", usuario_ad)


def consultar_usuarios_ad(usuarios_ad: list[str]) -> list[dict]:
    return _executar_em_lote("consultar_usuarios.ps1", usuarios_ad)


def bloquear_usuarios_ad(usuarios_ad: list[str]) -> list[dict]:
    return _executar_em_lote("bloquear_usuarios.ps1", usuarios_ad)


def desbloquear_usuarios_ad(usuarios_ad: list[str]) -> list[dict]:
    return _executar_em_lote("desbloquear_usuarios.ps1", usuarios_ad)


def _executar_em_lote(script_name: str, usuarios_ad: list[str]) -> list[dict]:
    usuarios_limpos = [usuario.strip() for usuario in usuarios_ad if usuario and usuario.strip()]
    if not usuarios_limpos:
        return []

    payload = _run_powershell_script_with_json(script_name, usuarios_limpos)
    if isinstance(payload, dict):
        return [_normalize_payload(payload, payload.get("usuario_ad", ""))]
    return [_normalize_payload(item, item.get("usuario_ad", "")) for item in payload]


def _run_powershell_script(script_name: str, usuario_ad: str) -> dict:
    script_path = AD_DIR / script_name
    shell_name = _resolve_powershell()
    if not shell_name:
        return _error_result(
            usuario_ad,
            "PowerShell nao encontrado. Instale/use o PowerShell do Windows ou `pwsh`.",
        )

    ad_server, vpn_group = _load_ad_runtime_config()
    command = [
        shell_name,
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script_path),
        "-UsuarioAd",
        usuario_ad,
        "-VpnGroup",
        vpn_group,
    ]
    if ad_server:
        command.extend(["-AdServer", ad_server])

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
        )
    except FileNotFoundError:
        return _error_result(usuario_ad, f"Executavel PowerShell nao encontrado: {shell_name}")
    except subprocess.SubprocessError as exc:
        return _error_result(usuario_ad, f"Falha ao executar PowerShell: {exc}")

    stdout = (result.stdout or "").strip()
    stderr = (result.stderr or "").strip()

    if result.returncode != 0 and not stdout:
        return _error_result(
            usuario_ad,
            stderr or f"Script PowerShell retornou codigo {result.returncode}.",
        )

    if not stdout:
        return _error_result(usuario_ad, stderr or "Script nao retornou saida JSON.")

    payload, stdout_warning = _parse_mixed_json_stdout(stdout)
    if payload is None:
        return _error_result(usuario_ad, f"Saida invalida do script: {stdout}")

    if stderr and payload.get("success"):
        payload["message"] = f"{payload.get('message', '')} | stderr: {stderr}".strip(" |")
    elif stderr and not payload.get("success") and not payload.get("message"):
        payload["message"] = stderr
    if stdout_warning and payload.get("success"):
        payload["message"] = f"{payload.get('message', '')} | aviso: {stdout_warning}".strip(" |")
    elif stdout_warning and not payload.get("message"):
        payload["message"] = stdout_warning

    return _normalize_payload(payload, usuario_ad, stderr=stderr)


def _run_powershell_script_with_json(script_name: str, payload_obj: list[str]) -> list[dict] | dict:
    script_path = AD_DIR / script_name
    shell_name = _resolve_powershell()
    if not shell_name:
        return _error_result("", "PowerShell nao encontrado. Instale/use o PowerShell do Windows ou `pwsh`.")

    ad_server, vpn_group = _load_ad_runtime_config()
    payload_base64 = base64.b64encode(
        json.dumps(payload_obj, ensure_ascii=False).encode("utf-8")
    ).decode("ascii")

    command = [
        shell_name,
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script_path),
        "-UsuariosBase64",
        payload_base64,
        "-VpnGroup",
        vpn_group,
    ]
    if ad_server:
        command.extend(["-AdServer", ad_server])

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=240,
            check=False,
        )
    except FileNotFoundError:
        return _error_result("", f"Executavel PowerShell nao encontrado: {shell_name}")
    except subprocess.SubprocessError as exc:
        return _error_result("", f"Falha ao executar PowerShell: {exc}")

    stdout = (result.stdout or "").strip()
    stderr = (result.stderr or "").strip()

    if result.returncode != 0 and not stdout:
        return _error_result("", stderr or f"Script PowerShell retornou codigo {result.returncode}.")
    if not stdout:
        return _error_result("", stderr or "Script nao retornou saida JSON.")

    payload, stdout_warning = _parse_mixed_json_stdout(stdout)
    if payload is None:
        return _error_result("", f"Saida invalida do script: {stdout}")

    if stderr:
        if isinstance(payload, list):
            for item in payload:
                if item.get("success"):
                    item["message"] = f"{item.get('message', '')} | stderr: {stderr}".strip(" |")
        elif isinstance(payload, dict) and payload.get("success"):
            payload["message"] = f"{payload.get('message', '')} | stderr: {stderr}".strip(" |")
    if stdout_warning:
        if isinstance(payload, list):
            for item in payload:
                if item.get("success"):
                    item["message"] = f"{item.get('message', '')} | aviso: {stdout_warning}".strip(" |")
                elif not item.get("message"):
                    item["message"] = stdout_warning
        elif isinstance(payload, dict) and payload.get("success"):
            payload["message"] = f"{payload.get('message', '')} | aviso: {stdout_warning}".strip(" |")
        elif isinstance(payload, dict) and not payload.get("message"):
            payload["message"] = stdout_warning

    return payload


def _resolve_powershell() -> str | None:
    if platform.system().lower() == "windows":
        for candidate in ("powershell", "pwsh"):
            if shutil.which(candidate):
                return candidate
        return None

    for candidate in ("pwsh", "powershell"):
        if shutil.which(candidate):
            return candidate
    return None


def _error_result(usuario_ad: str, message: str) -> dict:
    return {
        "success": False,
        "usuario_ad": usuario_ad,
        "ad_status": "ERRO",
        "vpn_status": "NP",
        "message": message,
        "user_found": False,
        "is_enabled": False,
        "is_in_printi_acesso": False,
        "already_in_desired_state": False,
    }


def _load_ad_runtime_config() -> tuple[str, str]:
    try:
        from apps.core.models import OperationalSettings

        operational_settings = OperationalSettings.get_solo()
        ad_server = (getattr(operational_settings, "ad_server", "") or "").strip()
        vpn_group = (getattr(operational_settings, "ad_vpn_group", "") or "").strip() or DEFAULT_VPN_GROUP
        return ad_server, vpn_group
    except Exception:
        return "", DEFAULT_VPN_GROUP


def _parse_mixed_json_stdout(stdout: str) -> tuple[dict | list | None, str]:
    cleaned = (stdout or "").strip()
    if not cleaned:
        return None, ""

    try:
        return json.loads(cleaned), ""
    except json.JSONDecodeError:
        pass

    json_start = None
    for marker in ('{"', "[{", "[", "{"):
        idx = cleaned.find(marker)
        if idx != -1:
            json_start = idx if json_start is None else min(json_start, idx)
    if json_start is None:
        return None, cleaned

    warning = cleaned[:json_start].strip()
    json_text = cleaned[json_start:].strip()
    try:
        return json.loads(json_text), warning
    except json.JSONDecodeError:
        return None, cleaned


def _normalize_payload(payload: dict, usuario_ad: str, *, stderr: str = "") -> dict:
    message = payload.get("message", stderr or "Sem mensagem")
    if stderr and payload.get("success"):
        message = f"{payload.get('message', '')} | stderr: {stderr}".strip(" |")
    return {
        "success": bool(payload.get("success")),
        "usuario_ad": payload.get("usuario_ad", usuario_ad),
        "ad_status": payload.get("ad_status", "ERRO"),
        "vpn_status": payload.get("vpn_status", "NP"),
        "message": message,
        "user_found": bool(payload.get("user_found", False)),
        "is_enabled": bool(payload.get("is_enabled", False)),
        "is_in_printi_acesso": bool(payload.get("is_in_printi_acesso", False)),
        "already_in_desired_state": bool(payload.get("already_in_desired_state", False)),
    }
