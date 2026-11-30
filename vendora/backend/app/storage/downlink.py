"""Signed local-download endpoint for `STORAGE_BACKEND=local`.

S3/R2 keys are served with native pre-signed URLs and never reach this route.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse, JSONResponse

from app.storage.storage_service import (
    StorageError,
    local_file_path,
    normalise_key,
    storage_backend,
    verify_local_url,
)
from app.utils import sanitize_filename

logger = logging.getLogger("vendora.storage.downlink")

router = APIRouter(prefix="/files", tags=["files"])


@router.get("/{storage_key:path}")
async def download_local(
    storage_key: str,
    expires: int = Query(...),
    sig: str = Query(...),
    download: str | None = Query(default=None),
):
    if storage_backend() != "local":
        return JSONResponse(
            status_code=404,
            content={
                "detail": "Local file links are disabled for this deployment",
                "code": "NOT_FOUND",
                "fields": None,
            },
        )
    try:
        key = normalise_key(storage_key)
    except StorageError:
        return JSONResponse(
            status_code=400,
            content={"detail": "Invalid storage key", "code": "INVALID_STORAGE_KEY", "fields": None},
        )
    if not verify_local_url(key, expires, sig):
        return JSONResponse(
            status_code=403,
            content={
                "detail": "This download link is invalid or has expired",
                "code": "INVALID_SIGNATURE",
                "fields": None,
            },
        )

    try:
        path = local_file_path(key)
    except StorageError:
        return JSONResponse(
            status_code=400,
            content={"detail": "Invalid storage key", "code": "INVALID_STORAGE_KEY", "fields": None},
        )
    if not path.is_file():
        return JSONResponse(
            status_code=404,
            content={"detail": "Document not found", "code": "FILE_NOT_FOUND", "fields": None},
        )

    filename = sanitize_filename(download or path.name)
    ext = path.suffix.lower().lstrip(".")
    mime_map = {
        "pdf": "application/pdf",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "xls": "application/vnd.ms-excel",
        "csv": "text/csv",
        "txt": "text/plain",
        "png": "image/png",
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
    }
    media_type = mime_map.get(ext, "application/octet-stream")
    return FileResponse(
        path,
        media_type=media_type,
        filename=filename,
        headers={"Cache-Control": "private, max-age=0, no-store"},
    )


__all__ = ["router"]
