from dataclasses import dataclass
from typing import Optional


@dataclass
class LangResponseArtifact:
    """
    Estrutura unificada de resposta gerada pelo LangGraph.
    Garante que o WhatsApp e outros canais saibam exatamente como
    entregar a resposta ao usuário, seja texto, imagem ou arquivo.
    """
    text: str
    media_path: Optional[str] = None
    media_type: Optional[str] = None  # "image" ou "document"
    error: Optional[str] = None
    needs_confirmation: bool = False
    needs_feedback: bool = False
    
    @property
    def is_error(self) -> bool:
        return self.error is not None
    
    @classmethod
    def from_dict(cls, data: dict) -> 'LangResponseArtifact':
        """
        Gera um artefato de resposta seguro a partir do dicionário retornado
        pelas tools ou pelo state do LangGraph.
        """
        tool_calls = data.get("tool_calls") or []
        first_tool_call = tool_calls[0] if tool_calls else {}
        
        media_path = (
            first_tool_call.get("media_path")
            or first_tool_call.get("output_path")
            or first_tool_call.get("downloaded_path")
            or first_tool_call.get("arquivo_saida")
        )
        media_type = None
        
        if media_path:
            # Infer simple media type based on extension
            lower_path = str(media_path).lower()
            if lower_path.endswith((".png", ".jpg", ".jpeg", ".gif")):
                media_type = "image"
            else:
                media_type = "document"

        # Tenta detectar confirmacao no texto ou na tool
        needs_conf = bool(first_tool_call.get("needs_confirmation"))
        text = str(data.get("text") or "")
        
        if not needs_conf and text:
            lowered = text.lower()
            if "confirme" in lowered or "confirmação" in lowered or "confirmacao" in lowered:
                needs_conf = True

        return cls(
            text=text or ("Ocorreu um erro interno." if data.get("error_message") else "Sem resposta."),
            media_path=str(media_path) if media_path else None,
            media_type=media_type,
            error=str(data.get("error_message")) if data.get("error_message") else None,
            needs_confirmation=needs_conf,
            needs_feedback=bool(data.get("needs_feedback"))
        )
