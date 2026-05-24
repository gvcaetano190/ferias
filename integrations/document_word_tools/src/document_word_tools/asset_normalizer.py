from __future__ import annotations

import re


HOSTNAME_RE = re.compile(r"\bPRINTI[\w-]*\b", re.IGNORECASE)
ST_LABELED_RE = re.compile(r"\b(?:ST|SERVICE\s*TAG|TAG)(?:\s*[:#-]\s*|\s+)([A-Z0-9-]{5,})\b", re.IGNORECASE)
ST_FALLBACK_RE = re.compile(r"\b(?=[A-Z0-9-]*\d)[A-Z0-9-]{6,}\b", re.IGNORECASE)
ACCESSORY_MARKERS = (" com ", " c/ ", " + ")


def normalizar_ativo_texto(texto: str) -> dict[str, object]:
    original = " ".join(str(texto).strip().split())
    if not original:
        raise ValueError("texto e obrigatorio.")

    remaining = original
    hostname = _extract_hostname(remaining)
    if hostname:
        remaining = _remove_token(remaining, hostname)

    st = _extract_st(remaining, hostname)
    if st:
        remaining = _remove_st(remaining, st)

    modelo_text, acessorios = _split_acessorios(remaining)
    modelo = _clean_modelo(modelo_text)

    missing = [field for field, value in (("modelo", modelo), ("hostname", hostname), ("st", st)) if not value]
    return {
        "status": "ok" if not missing else "incompleto",
        "ativo": {
            "modelo": modelo,
            "hostname": hostname,
            "st": st,
            "acessorios": acessorios,
        },
        "faltando": missing,
        "texto_original": original,
    }


def _extract_hostname(text: str) -> str:
    match = HOSTNAME_RE.search(text)
    return match.group(0).upper() if match else ""


def _extract_st(text: str, hostname: str) -> str:
    labeled = ST_LABELED_RE.search(text)
    if labeled:
        return labeled.group(1).upper()

    for match in reversed(list(ST_FALLBACK_RE.finditer(text))):
        token = match.group(0).upper()
        if token != hostname.upper() and not token.startswith("PRINTI"):
            return token
    return ""


def _remove_token(text: str, token: str) -> str:
    return re.sub(rf"\b{re.escape(token)}\b", " ", text, flags=re.IGNORECASE)


def _remove_st(text: str, st: str) -> str:
    patterns = [
        rf"\b(?:ST|SERVICE\s*TAG|TAG)\s*[:#-]?\s*{re.escape(st)}\b",
        rf"\b{re.escape(st)}\b",
    ]
    result = text
    for pattern in patterns:
        result = re.sub(pattern, " ", result, flags=re.IGNORECASE)
    return result


def _split_acessorios(text: str) -> tuple[str, str]:
    lowered = text.lower()
    positions = [(lowered.find(marker), marker) for marker in ACCESSORY_MARKERS if lowered.find(marker) >= 0]
    if not positions:
        return text, ""

    index, marker = min(positions, key=lambda item: item[0])
    return text[:index], _clean_acessorios(text[index + len(marker):])


def _clean_modelo(text: str) -> str:
    cleaned = re.sub(r"\b(?:modelo|ativo|hostname|service\s*tag|tag|st)\b\s*[:#-]?", " ", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*[-+]\s*$", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -+")
    return cleaned


def _clean_acessorios(text: str) -> str:
    cleaned = " ".join(text.strip().split())
    cleaned = re.sub(r"\s+\+\s+", " + ", cleaned)
    cleaned = re.sub(r"\s+mais\s+", " + ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bkit\s+mouse\s+e\s+teclado\b", "Kit Mouse e Teclado", cleaned, flags=re.IGNORECASE)
    return cleaned
