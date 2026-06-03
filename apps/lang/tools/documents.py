from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from apps.lang.tools.base import BaseTool, ToolContext
from integrations.document_word_tools import executar_tool_documento
from integrations.document_word_tools.config import DocumentToolSettings


DOCUMENT_TOOLS_BASE_DIR = Path(__file__).resolve().parents[3] / "integrations" / "document_word_tools"


def _document_tool_settings() -> DocumentToolSettings:
    return DocumentToolSettings(base_dir=DOCUMENT_TOOLS_BASE_DIR)


class DocumentoTool(BaseTool):
    document_tool_name: str = ""
    requires_confirmation = False

    def _run_document_tool(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return executar_tool_documento(
            self.document_tool_name,
            arguments,
            settings=_document_tool_settings(),
        )


class LerDocumentoTool(DocumentoTool):
    name = "ler_documento"
    document_tool_name = "ler_documento"
    description = "Le um arquivo DOCX ou PDF e retorna texto ou markdown."
    capability_group = "Documentos"
    capability_examples = ["leia o documento /caminho/arquivo.docx"]

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        caminho = str(arguments.get("caminho") or "").strip()
        if not caminho:
            return {"tool": self.name, "success": False, "message": "Informe o caminho do arquivo para leitura."}
        payload = {"caminho": caminho}
        if arguments.get("modo"):
            payload["modo"] = arguments["modo"]
        result = self._run_document_tool(payload)
        return {"tool": self.name, "success": result.get("status") == "ok", **result}


class EscreverDocumentoTool(DocumentoTool):
    name = "escrever_documento"
    document_tool_name = "escrever_documento"
    description = "Edita um documento DOCX existente e salva uma nova versao."
    capability_group = "Documentos"
    capability_examples = ["edite o documento trocando placeholders e salve uma copia"]

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        entrada = str(arguments.get("arquivo_entrada") or "").strip()
        saida = str(arguments.get("arquivo_saida") or "").strip()
        substituicoes = arguments.get("substituicoes")
        if not entrada or not saida or not isinstance(substituicoes, dict):
            return {
                "tool": self.name,
                "success": False,
                "message": "Informe arquivo_entrada, arquivo_saida e substituicoes.",
            }
        result = self._run_document_tool(
            {
                "arquivo_entrada": entrada,
                "arquivo_saida": saida,
                "substituicoes": substituicoes,
            }
        )
        return {"tool": self.name, "success": result.get("status") == "ok", **result}


class CriarDocumentoTool(DocumentoTool):
    name = "criar_documento"
    document_tool_name = "criar_documento"
    description = "Cria um documento Word ou PDF a partir de template e dados."
    capability_group = "Documentos"
    capability_examples = [
        "crie um documento a partir de um template docx",
        "crie um pdf de comodato com dados estruturados",
    ]

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        tipo = str(arguments.get("tipo") or "").strip()
        if not tipo:
            return {"tool": self.name, "success": False, "message": "Informe o tipo do documento a criar."}
        result = self._run_document_tool(dict(arguments))
        return {"tool": self.name, "success": result.get("status") == "ok", **result}


class GerarTermoComodatoTool(DocumentoTool):
    name = "gerar_termo_comodato"
    document_tool_name = "gerar_termo_comodato"
    description = "Gera e valida termo de comodato em PDF para equipamentos."
    capability_group = "Documentos"
    capability_examples = [
        "gere um termo de comodato para Gabriel com notebook Dell G15 PRINTI123 ST1213GG",
        "crie o comodato da Ana para MacBook PRINTI500 STABC123 com carregador",
    ]

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        payload = self._build_payload(arguments)
        try:
            result = self._run_document_tool(payload)
        except ValueError as exc:
            return {
                "tool": self.name,
                "success": False,
                "message": str(exc),
            }

        return {
            "tool": self.name,
            "success": result.get("status") == "ok" and result.get("valido") is True,
            **result,
        }

    def _build_payload(self, arguments: dict[str, Any]) -> dict[str, Any]:
        if arguments.get("nome_colaborador") and arguments.get("ativos"):
            return {
                "nome_colaborador": arguments["nome_colaborador"],
                "ativos": arguments["ativos"],
            }
        if arguments.get("nome_colaborador") and arguments.get("ativo_texto"):
            return {
                "nome_colaborador": self._title_name(str(arguments["nome_colaborador"])),
                "ativos": [self._single_asset_from_text(str(arguments["ativo_texto"]))],
            }

        query = str(arguments.get("query") or "").strip()
        if not query:
            raise ValueError("Informe nome_colaborador e ativos, ou uma query com os dados do comodato.")

        structured = self._extract_structured_query(query)
        if structured is not None:
            return structured

        nome_colaborador, ativo_texto = self._extract_query_parts(query)
        ativo = executar_tool_documento(
            "normalizar_ativo",
            {"texto": ativo_texto},
            settings=_document_tool_settings(),
        )
        faltando = ativo.get("faltando") or []
        if faltando:
            campos = ", ".join(faltando)
            raise ValueError(f"Nao consegui montar o comodato ainda. Faltam os campos do ativo: {campos}.")

        return {
            "nome_colaborador": nome_colaborador,
            "ativos": [ativo["ativo"]],
        }

    def _extract_query_parts(self, query: str) -> tuple[str, str]:
        normalized = " ".join(query.split())
        lowered = normalized.lower()
        marker = " para "
        if marker not in lowered:
            raise ValueError(
                "Para gerar o comodato pela frase livre, use algo como: "
                "'gere o termo do Gabriel para Notebook Dell G15 PRINTI123 ST1213GG'."
            )

        before, after = normalized.split(marker, 1)
        nome = before
        for prefix in (
            "gere o termo de comodato do ",
            "gere o termo do ",
            "crie o termo de comodato do ",
            "crie o termo do ",
            "crie o comodato do ",
            "gere o comodato do ",
            "comodato do ",
            "termo do ",
        ):
            if before.lower().startswith(prefix):
                nome = before[len(prefix):]
                break
        nome = nome.strip(" .:-")
        if not nome:
            raise ValueError("Nao consegui identificar o nome do colaborador no pedido do comodato.")
        nome = " ".join(part.capitalize() for part in nome.split())
        return nome, after.strip()

    def _extract_structured_query(self, query: str) -> dict[str, Any] | None:
        normalized = " ".join(query.strip().split())
        name_match = re.search(
            r"\b(?:termo(?:\s+de\s+comodato)?|comodato)\s+(?:para|do|da|de)\s+(?:o|a)?\s*(?P<nome>.+?)(?=,\s*(?:maquina|máquina|notebook|monitor)\b)",
            normalized,
            flags=re.IGNORECASE,
        )
        if not name_match:
            return None

        nome = self._title_name(name_match.group("nome"))
        asset_text = normalized[name_match.end():].strip(" ,.;:-")
        if not nome or not asset_text:
            return None

        try:
            ativo = self._single_asset_from_text(asset_text)
        except ValueError:
            return None

        return {
            "nome_colaborador": nome,
            "ativos": [ativo],
        }

    def _single_asset_from_text(self, asset_text: str) -> dict[str, str]:
        clean = " ".join(asset_text.strip(" ,.;:-").split())
        hostname_match = re.search(r"\b(PRINTI[A-Z0-9]+)\b", clean, flags=re.IGNORECASE)
        hostname = hostname_match.group(1).upper() if hostname_match else ""
        st_match = re.search(r"\b(?:ST|Service\s+Tag)\s*:?\s*(?P<st>[A-Z0-9]+)", clean, flags=re.IGNORECASE)
        if not st_match:
            raise ValueError("Nao consegui identificar a ST/Service Tag no ativo_texto.")

        model_end = hostname_match.start() if hostname_match else st_match.start()
        modelo_raw = clean[:model_end].strip(" ,.;:-")
        after_st = clean[st_match.end():].strip(" ,.;:-+")
        lowered = modelo_raw.lower()
        if lowered.startswith(("maquina", "máquina")):
            modelo = "Maquina"
        else:
            modelo = self._title_name(modelo_raw)
        if not modelo:
            modelo = "Maquina" if hostname else "Equipamento"

        ativo = {
            "modelo": modelo,
            "hostname": hostname,
            "st": st_match.group("st").upper(),
        }
        if after_st:
            ativo["acessorios"] = self._normalize_equipment_text(after_st)
        return ativo

    @staticmethod
    def _normalize_equipment_text(value: str) -> str:
        cleaned = " ".join(value.strip(" ,.;:-+").split())
        cleaned = re.sub(r",\s*(?=(?:ST|Service\s+Tag)\b)", " - ", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r",\s*(?=kit\b)", " + ", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\bmais\b", "+", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*\+\s*", " + ", cleaned)
        cleaned = re.sub(r"\bmonitor\b", "Monitor", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\bdell\b", "Dell", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\bservice\s+tag\b", "Service Tag", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\bst\s*:\s*", "Service Tag: ", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\bkit\s+mouse\s+e\s+teclado\b", "Kit Mouse e Teclado", cleaned, flags=re.IGNORECASE)
        return cleaned.strip(" +")

    @staticmethod
    def _title_name(value: str) -> str:
        small_words = {"de", "da", "do", "das", "dos", "e"}
        parts = []
        for raw_part in value.strip(" ,.;:-").split():
            lowered = raw_part.lower()
            if lowered in small_words:
                parts.append(lowered)
            elif lowered in {"st", "printi"}:
                parts.append(lowered.upper())
            else:
                parts.append(lowered.capitalize())
        return " ".join(parts)


class NormalizarAtivoTool(DocumentoTool):
    name = "normalizar_ativo"
    document_tool_name = "normalizar_ativo"
    description = "Transforma descricao livre de ativo em modelo, hostname, ST e acessorios."
    capability_group = "Documentos"
    capability_examples = [
        "normalize o ativo Notebook Dell G15 PRINTI123 ST1213GG com carregador",
    ]

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        texto = str(arguments.get("texto") or arguments.get("query") or "").strip()
        if not texto:
            return {
                "tool": self.name,
                "success": False,
                "message": "Informe o texto do ativo para normalizar.",
            }
        result = self._run_document_tool({"texto": texto})
        return {
            "tool": self.name,
            "success": result.get("status") == "ok",
            **result,
        }


class ListarTemplatesDocumentoTool(DocumentoTool):
    name = "listar_templates_documento"
    document_tool_name = "listar_templates"
    description = "Lista os templates DOCX e PDF disponiveis para geracao de documentos."
    capability_group = "Documentos"
    capability_examples = [
        "quais templates de documento estao disponiveis?",
    ]

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        result = self._run_document_tool({})
        return {
            "tool": self.name,
            "success": result.get("status") == "ok",
            **result,
        }


class ValidarTermoComodatoTool(DocumentoTool):
    name = "validar_termo_comodato"
    document_tool_name = "validar_termo_comodato"
    description = "Valida um PDF de comodato gerado pelo fluxo de documentos."
    capability_group = "Documentos"
    capability_examples = [
        "valide o termo de comodato /caminho/arquivo.pdf",
    ]

    def run(self, arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        arquivo = str(arguments.get("arquivo") or "").strip()
        if not arquivo:
            return {
                "tool": self.name,
                "success": False,
                "message": "Informe o caminho do arquivo PDF para validar.",
            }
        result = self._run_document_tool(
            {
                "arquivo": arquivo,
                **({"ativos": arguments["ativos"]} if arguments.get("ativos") else {}),
            }
        )
        return {
            "tool": self.name,
            "success": result.get("valido") is True,
            **result,
        }
