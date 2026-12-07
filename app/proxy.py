"""
Docling GWDG Proxy
==================

FastAPI-Anwendung, die gegenüber Open WebUI eine ``docling-serve``-kompatible
API bereitstellt (``POST /v1/convert/file``, Multipart-Feld ``files``) und die
Anfragen an den GWDG-Docling-Dienst weiterleitet.

Copyright (c) 2024, the docling-gwdg-proxy contributors
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this
   list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its contributors
   may be used to endorse or promote products derived from this software
   without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
"""

from __future__ import annotations

import logging
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

import httpx
import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse


def _configure_logging() -> logging.Logger:
    """Konfiguriert das Logging auf stderr und liefert den Modul-Logger."""
    raw_level = os.getenv("LOG_LEVEL", "INFO").strip().upper()
    level = getattr(logging, raw_level, None)
    if not isinstance(level, int):
        level = logging.INFO

    logging.basicConfig(
        level=level,
        stream=sys.stderr,
        format="%(asctime)s %(levelname)-8s [%(name)s] %(message)s",
    )
    return logging.getLogger("docling-gwdg-proxy")


def _get_env_int(name: str, default: int, log: logging.Logger) -> int:
    """Liest eine Ganzzahl aus der Umgebung und fällt robust auf ``default`` zurück."""
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError:
        log.warning(
            "Umgebungsvariable %s hat keinen gültigen Ganzzahlwert (%r) - Fallback auf %d.",
            name,
            raw,
            default,
        )
        return default


logger: logging.Logger = _configure_logging()

# FIX: Der Variablenname enthielt ein Leerzeichen ("GWDG_API_ KEY") und wurde
# deshalb nie gelesen; korrekt ist "GWDG_API_KEY".
GWDG_API_KEY: str = os.getenv("GWDG_API_KEY", "")

# FIX: Der Default-Endpunkt muss auf "/file" enden, sonst antwortet GWDG mit 404.
GWDG_API_URL: str = os.getenv(
    "GWDG_API_URL",
    "https://chat-ai.academiccloud.de/v1/documents/convert/file",
)

GWDG_TIMEOUT: int = _get_env_int("GWDG_TIMEOUT", 180, logger)

if not GWDG_API_KEY:
    logger.warning(
        "GWDG_API_KEY ist nicht gesetzt - Konvertierungsanfragen werden mit HTTP 500 abgelehnt."
    )

app = FastAPI(title="Docling GWDG Proxy", version="0.2.0")


@app.get("/health")
async def health() -> Dict[str, str]:
    """Einfacher Liveness-Check für Container-Orchestrierung."""
    return {"status": "ok"}


@app.get("/")
async def root() -> Dict[str, Any]:
    """Gibt Basisinformationen und den Konfigurationszustand zurück."""
    return {
        "name": "Docling GWDG Proxy",
        "status": "ok",
        "version": app.version,
        "gwdg_configured": bool(GWDG_API_KEY),
        "upstream": GWDG_API_URL,
    }


@app.post("/v1/convert/file")
async def convert_file(
    files: List[UploadFile] = File(...),
    image_export_mode: Optional[str] = Form(None),
    include_images: Optional[bool] = Form(None),
    pdf_backend: Optional[str] = Form(None),
    do_ocr: Optional[bool] = Form(None),
    force_ocr: Optional[bool] = Form(None),
    do_formula_enrichment: Optional[bool] = Form(None),
    do_code_enrichment: Optional[bool] = Form(None),
    code_formula_preset: Optional[str] = Form(None),
    table_mode: Optional[str] = Form(None),
    pipeline: Optional[str] = Form(None),
    do_picture_description: Optional[bool] = Form(None),
    picture_description_api: Optional[str] = Form(None),
) -> JSONResponse:
    """Nimmt Dokumente entgegen, konvertiert sie über GWDG und liefert

    eine Antwort im ``docling-serve``-Schema zurück.
    """
    if not GWDG_API_KEY:
        raise HTTPException(status_code=500, detail="GWDG_API_KEY not configured")

    # FIX: Multipart-Feldname muss "files" heißen - GWDG/docling-serve erwartet
    # dieses Feld, nicht "document".
    multipart_files: List[Tuple[str, Tuple[str, bytes, str]]] = []
    for upload in files:
        content: bytes = await upload.read()
        if not content:
            raise HTTPException(
                status_code=400,
                detail=f"Datei '{upload.filename or 'upload'}' ist leer.",
            )
        multipart_files.append(
            (
                "files",
                (
                    upload.filename or "upload",
                    content,
                    upload.content_type or "application/octet-stream",
                ),
            )
        )

    # Nur tatsächlich übermittelte Formularfelder weiterreichen.
    optional_fields: Dict[str, Any] = {
        "image_export_mode": image_export_mode,
        "include_images": include_images,
        "pdf_backend": pdf_backend,
        "do_ocr": do_ocr,
        "force_ocr": force_ocr,
        "do_formula_enrichment": do_formula_enrichment,
        "do_code_enrichment": do_code_enrichment,
        "code_formula_preset": code_formula_preset,
        "table_mode": table_mode,
        "pipeline": pipeline,
        "do_picture_description": do_picture_description,
        "picture_description_api": picture_description_api,
    }
    data: Dict[str, Any] = {
        key: value for key, value in optional_fields.items() if value is not None
    }

    headers: Dict[str, str] = {
        "Authorization": f"Bearer {GWDG_API_KEY}",
        "accept": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=GWDG_TIMEOUT) as client:
            response = await client.post(
                GWDG_API_URL,
                headers=headers,
                files=multipart_files,
                data=data,
            )
            response.raise_for_status()
            payload: Dict[str, Any] = response.json()
    except httpx.HTTPStatusError as exc:
        body_snippet: str = (exc.response.text or "")[:500]
        logger.error(
            "GWDG antwortete mit HTTP %s: %s",
            exc.response.status_code,
            body_snippet,
        )
        raise HTTPException(
            status_code=exc.response.status_code,
            detail=f"GWDG-Fehler {exc.response.status_code}: {body_snippet}",
        ) from exc
    except httpx.RequestError as exc:
        logger.error("Verbindungsfehler zum GWDG-Dienst: %s", exc)
        raise HTTPException(
            status_code=502,
            detail=f"Kommunikation mit dem GWDG-Dienst fehlgeschlagen: {exc}",
        ) from exc
    except Exception as exc:  # noqa: BLE001 - letzte Verteidigungslinie
        logger.error("Unerwarteter Fehler bei der Konvertierung", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Unerwarteter Fehler bei der Konvertierung: {exc}",
        ) from exc

    # FIX: GWDG liefert das Markdown nicht unter "markdown", sondern
    # verschachtelt in "document.md_content".
    document: Dict[str, Any] = payload.get("document") or {}

    result: Dict[str, Any] = {
        "status": payload.get("status", "success"),
        "processing_time": payload.get("processing_time", 0.0),
        "timings": payload.get("timings", {}),
        "errors": payload.get("errors", []),
        "confidence": payload.get("confidence", {}),
        "md_content": document.get("md_content") or "",
        "json_content": document.get("json_content") or {},
        "html_content": document.get("html_content") or "",
        "text_content": document.get("text_content") or "",
        "doctags_content": document.get("doctags_content") or "",
        "filename": document.get("filename") or "",
    }
    return JSONResponse(result)


if __name__ == "__main__":
    uvicorn.run("proxy:app", host="127.0.0.1", port=5001)
