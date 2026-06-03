from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AtivoComodato:
    modelo: str
    st: str
    hostname: str = ""
    acessorios: str | None = None

    @property
    def ativo(self) -> str:
        return f"{self.modelo} - {self.hostname}" if self.hostname else self.modelo


def normalizar_ativos(raw_ativos: object) -> list[AtivoComodato]:
    if not isinstance(raw_ativos, list) or not raw_ativos:
        raise ValueError("ativos deve ser uma lista com pelo menos um ativo.")

    ativos: list[AtivoComodato] = []
    for index, item in enumerate(raw_ativos, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"Ativo {index} deve ser um objeto/dict.")

        modelo = str(item.get("modelo") or "").strip()
        hostname = str(item.get("hostname") or "").strip()
        if not modelo:
            raise ValueError(f"Ativo {index} precisa do campo modelo.")

        st = str(item.get("st") or "").strip()
        if not st:
            raise ValueError(f"Ativo {index} precisa de st.")

        acessorios = _normalizar_acessorios(str(item.get("acessorios") or ""))
        ativos.append(
            AtivoComodato(
                modelo=modelo,
                hostname=hostname,
                st=st,
                acessorios=acessorios,
            )
        )

    return ativos


def formatar_bloco_ativos(ativos: list[AtivoComodato]) -> str:
    blocos = []
    for ativo in ativos:
        linha = f"Ativo: {ativo.modelo}"
        if ativo.hostname:
            linha = f"{linha} - {ativo.hostname}"
        linha = f"{linha} - Service Tag: {ativo.st}"
        if ativo.acessorios:
            linha = f"{linha} + {ativo.acessorios}"

        blocos.append(linha)

    return "\n".join(blocos)


def nome_arquivo_comodato(nome_colaborador: str, ativos: list[AtivoComodato], extensao: str) -> str:
    primeiro = ativos[0]
    identificador = primeiro.hostname or primeiro.st or primeiro.modelo
    nome = f"Comodato de Equipamentos - {nome_colaborador} - {identificador}"
    return f"{sanitize_filename(nome)}.{extensao.lstrip('.')}"


def sanitize_filename(nome: str) -> str:
    cleaned = unicodedata.normalize("NFC", nome)
    invalid_chars = '<>:"/\\|?*'
    cleaned = "".join(char for char in cleaned if char not in invalid_chars and ord(char) >= 32)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned.rstrip(" .") or "documento"


def build_output_path(output_dir: Path, nome_colaborador: str, ativos: list[AtivoComodato], extensao: str) -> Path:
    return output_dir / nome_arquivo_comodato(nome_colaborador, ativos, extensao)


def _normalizar_acessorios(value: str) -> str | None:
    cleaned = " ".join(value.strip().split())
    if not cleaned:
        return None

    cleaned = re.sub(r"\s+\+\s+", " + ", cleaned)
    cleaned = re.sub(r"\s+mais\s+", " + ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bkit\s+mouse\s+e\s+teclado\b", "Kit Mouse e Teclado", cleaned, flags=re.IGNORECASE)
    return cleaned
