from __future__ import annotations

from pathlib import Path

from .config import DEFAULT_SETTINGS, DocumentToolSettings


class PathValidationError(ValueError):
    pass


def resolve_safe_path(
    caminho: str,
    *,
    allowed_suffixes: set[str] | None = None,
    must_exist: bool = True,
    settings: DocumentToolSettings = DEFAULT_SETTINGS,
) -> Path:
    path = Path(caminho)
    if not path.is_absolute():
        path = settings.base_dir / path

    resolved = path.resolve()
    if not any(_is_relative_to(resolved, root) for root in settings.allowed_roots):
        allowed = ", ".join(str(root) for root in settings.allowed_roots)
        raise PathValidationError(f"Arquivo fora das pastas permitidas: {allowed}")

    if allowed_suffixes and resolved.suffix.lower() not in allowed_suffixes:
        suffixes = ", ".join(sorted(allowed_suffixes))
        raise PathValidationError(f"Extensao invalida. Permitidas: {suffixes}")

    if must_exist and not resolved.exists():
        raise PathValidationError(f"Arquivo nao encontrado: {resolved}")

    if not must_exist:
        resolved.parent.mkdir(parents=True, exist_ok=True)

    return resolved


def ensure_different_paths(entrada: Path, saida: Path) -> None:
    if entrada.resolve() == saida.resolve():
        raise PathValidationError("A saida nao pode sobrescrever o arquivo de entrada.")


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False

