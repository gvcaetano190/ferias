from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path


class PdfConversionError(RuntimeError):
    pass


def converter_docx_para_pdf(docx_path: str | Path, pdf_path: str | Path) -> Path:
    docx = Path(docx_path).resolve()
    pdf = Path(pdf_path).resolve()
    pdf.parent.mkdir(parents=True, exist_ok=True)

    soffice = _find_soffice()
    if not soffice:
        raise PdfConversionError(
            "LibreOffice/soffice nao encontrado. Instale LibreOffice para converter DOCX em PDF."
        )

    with tempfile.TemporaryDirectory(prefix="docx-pdf-") as tmp:
        tmp_path = Path(tmp)
        cmd = [
            soffice,
            "--headless",
            "--convert-to",
            "pdf",
            "--outdir",
            str(tmp_path),
            str(docx),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise PdfConversionError((proc.stderr or proc.stdout or "Falha ao converter DOCX para PDF.").strip())

        generated = tmp_path / f"{docx.stem}.pdf"
        if not generated.exists():
            raise PdfConversionError("LibreOffice terminou sem gerar o PDF esperado.")

        shutil.copyfile(generated, pdf)
        return pdf


def _find_soffice() -> str | None:
    candidates = [
        shutil.which("soffice"),
        shutil.which("libreoffice"),
        "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return str(candidate)
    return None

