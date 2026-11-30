"""Unified document storage: AWS S3 / Cloudflare R2 via boto3, or local disk.

Guarantees enforced here (never in callers):
* strict MIME allowlist with magic-byte sniffing,
* 10 MB hard limit (`MAX_UPLOAD_MB`),
* sanitized, tenant-namespaced keys: `org/<org_id>/<prefix>/<yyyymm>/<uuid8>-<name>`,
* path-traversal protection on read as well as write,
* time-limited HMAC-signed URLs for `STORAGE_BACKEND=local`
  (S3/R2 use native pre-signed URLs).
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from app.config import settings
from app.utils import sanitize_filename

logger = logging.getLogger("vendora.storage")

# --- Allowlist -------------------------------------------------------------
PDF_MIME = "application/pdf"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CSV_MIME = "text/csv"
PNG_MIME = "image/png"
JPEG_MIME = "image/jpeg"

ALLOWED_MIME_TYPES: dict[str, str] = {
    PDF_MIME: "pdf",
    XLSX_MIME: "xlsx",
    "application/vnd.ms-excel": "xls",
    CSV_MIME: "csv",
    "text/plain": "txt",
    PNG_MIME: "png",
    JPEG_MIME: "jpg",
    "image/jpg": "jpg",
}
ALLOWED_EXTENSIONS = {"pdf", "xlsx", "xls", "csv", "txt", "png", "jpg", "jpeg"}
GENERIC_MIME = "application/octet-stream"
MAX_UPLOAD_BYTES = settings.max_upload_bytes
PRESIGN_EXPIRES_SECONDS = settings.s3_presign_expires_seconds

_EXTENSION_TO_MIME = {
    "pdf": PDF_MIME,
    "xlsx": XLSX_MIME,
    "xls": "application/vnd.ms-excel",
    "csv": CSV_MIME,
    "txt": "text/plain",
    "png": PNG_MIME,
    "jpg": JPEG_MIME,
    "jpeg": JPEG_MIME,
}


class StorageError(Exception):
    """Upload/storage failure with an HTTP status and machine code."""

    def __init__(self, detail: str, *, status_code: int = 400, code: str = "STORAGE_ERROR") -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code
        self.code = code


# --- Backend selection -----------------------------------------------------


def storage_backend() -> str:
    backend = (settings.storage_backend or "local").strip().lower()
    return "s3" if backend in {"s3", "r2", "cloudflare", "aws"} else "local"


def _s3_configured() -> bool:
    return bool(settings.s3_bucket and settings.s3_access_key and settings.s3_secret_key)


def _s3_client():  # noqa: ANN202 - boto3 client type
    try:
        import boto3
    except ImportError as exc:  # pragma: no cover - boto3 is a hard dependency
        raise StorageError(
            "boto3 is not installed but STORAGE_BACKEND=s3",
            status_code=500,
            code="STORAGE_MISCONFIGURED",
        ) from exc

    return boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint_url or None,
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key,
        region_name=settings.s3_region or "auto",
    )


def _root() -> Path:
    root = settings.local_storage_path
    root.mkdir(parents=True, exist_ok=True)
    return root


# --- Validation ------------------------------------------------------------


def _sniff(content: bytes) -> str | None:
    """Detect PDF / PNG / JPEG / ZIP(xlsx) from magic bytes."""
    if content.startswith(b"%PDF"):
        return PDF_MIME
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return PNG_MIME
    if content.startswith(b"\xff\xd8\xff"):
        return JPEG_MIME
    if content.startswith(b"PK\x03\x04"):
        return "zip"  # xlsx container
    return None


def _extension(filename: str) -> str:
    return Path(filename).suffix.lower().lstrip(".")


def validate_upload(filename: str, content: bytes, declared_mime: str | None = None) -> tuple[str, str]:
    """Validate an upload and return `(sanitized_name, mime_type)`.

    Raises `StorageError` with the contract codes on rejection.
    """
    if not content:
        raise StorageError("The uploaded file is empty", status_code=400, code="EMPTY_FILE")
    if len(content) > MAX_UPLOAD_BYTES:
        raise StorageError(
            f"File exceeds the {settings.max_upload_mb} MB limit",
            status_code=413,
            code="FILE_TOO_LARGE",
        )

    safe_name = sanitize_filename(filename or "upload")
    extension = _extension(safe_name)
    declared = (declared_mime or "").split(";")[0].strip().lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise StorageError(
            "Only PDF, XLSX, CSV, PNG and JPG files are accepted",
            status_code=415,
            code="UNSUPPORTED_FILE_TYPE",
        )
    if declared and declared != GENERIC_MIME and declared not in ALLOWED_MIME_TYPES:
        raise StorageError(
            f"Content type '{declared_mime}' is not allowed",
            status_code=415,
            code="UNSUPPORTED_FILE_TYPE",
        )

    sniffed = _sniff(content)
    expected = _EXTENSION_TO_MIME.get(extension)
    # CSV/TXT have no magic bytes: accept when the content looks like text.
    if expected in {CSV_MIME, "text/plain"}:
        try:
            sample = content[:2048].decode("utf-8")
        except UnicodeDecodeError:
            raise StorageError(
                "This file does not look like valid CSV/text content",
                status_code=415,
                code="UNSUPPORTED_FILE_TYPE",
            ) from None
        if sniffed in {PDF_MIME, PNG_MIME, JPEG_MIME}:
            raise StorageError(
                "File content does not match its .csv extension",
                status_code=415,
                code="UNSUPPORTED_FILE_TYPE",
            )
        control_chars = sum(1 for char in sample if ord(char) < 32 and char not in "\r\n\t")
        if sample and control_chars / len(sample) > 0.02:
            raise StorageError(
                "This file contains binary data and is not valid CSV/text",
                status_code=415,
                code="UNSUPPORTED_FILE_TYPE",
            )
        return safe_name, expected

    if sniffed is None:
        raise StorageError(
            "File content could not be verified; upload a genuine PDF, XLSX, PNG or JPG",
            status_code=415,
            code="UNSUPPORTED_FILE_TYPE",
        )
    if extension in {"xlsx", "xls"} and sniffed != "zip":
        raise StorageError(
            "Spreadsheet content does not match its extension",
            status_code=415,
            code="UNSUPPORTED_FILE_TYPE",
        )
    if expected and sniffed != expected and sniffed != "zip":
        raise StorageError(
            f"File content ({sniffed}) does not match the .{extension} extension",
            status_code=415,
            code="UNSUPPORTED_FILE_TYPE",
        )
    if declared and declared != GENERIC_MIME and declared != expected:
        # Mismatched declared MIME is a classic spoofing signal.
        raise StorageError(
            f"Declared content type '{declared}' does not match .{extension}",
            status_code=415,
            code="UNSUPPORTED_FILE_TYPE",
        )
    return safe_name, expected or PDF_MIME


# --- Key handling ----------------------------------------------------------


def build_key(*, org_id: uuid.UUID | str, prefix: str, filename: str) -> str:
    """Tenant-namespaced, collision-free object key."""
    safe_name = sanitize_filename(filename)
    month = datetime.now(UTC).strftime("%Y%m")
    clean_prefix = sanitize_filename(prefix or "documents").replace(".", "-")
    return f"org/{org_id}/{clean_prefix}/{month}/{uuid.uuid4().hex[:8]}-{safe_name}"


def normalise_key(storage_key: str) -> str:
    """Reject any `..` segment and leading slashes."""
    if not storage_key or storage_key.startswith("/") or "\x00" in storage_key:
        raise StorageError("Invalid storage key", status_code=400, code="INVALID_STORAGE_KEY")
    parts = storage_key.replace("\\", "/").split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise StorageError("Invalid storage key", status_code=400, code="INVALID_STORAGE_KEY")
    return "/".join(parts)


def local_file_path(storage_key: str) -> Path:
    """Resolve a key to a path inside the storage root (traversal-safe)."""
    key = normalise_key(storage_key)
    root = _root().resolve()
    target = (root / key).resolve()
    if root != target and root not in target.parents:
        raise StorageError("Invalid storage key", status_code=400, code="INVALID_STORAGE_KEY")
    return target


# --- Signed local URLs -----------------------------------------------------


def _sign(key: str, expires: int) -> str:
    payload = f"{key}|{expires}".encode()
    return hmac.new(settings.jwt_secret.encode(), payload, hashlib.sha256).hexdigest()


def sign_local_url(storage_key: str, *, filename: str | None = None, expires_in: int | None = None) -> str:
    key = normalise_key(storage_key)
    ttl = int(expires_in or PRESIGN_EXPIRES_SECONDS)
    expires = int(time.time()) + ttl
    signature = _sign(key, expires)
    base = settings.app_base_url.rstrip("/")
    url = f"{base}/api/v1/files/{quote(key)}?expires={expires}&sig={signature}"
    if filename:
        url += f"&download={quote(filename)}"
    return url


def verify_local_url(storage_key: str, expires: int | str, signature: str) -> bool:
    try:
        key = normalise_key(storage_key)
        expires_int = int(expires)
    except (StorageError, TypeError, ValueError):
        return False
    if expires_int < int(time.time()):
        return False
    expected = _sign(key, expires_int)
    return hmac.compare_digest(expected, signature or "")


# --- Operations ------------------------------------------------------------


async def upload_file(
    *,
    org_id: uuid.UUID | str,
    key_prefix: str,
    filename: str,
    content: bytes,
    content_type: str | None = None,
) -> str:
    """Validate, store and return the storage key."""
    safe_name, mime = validate_upload(filename, content, content_type)
    key = build_key(org_id=org_id, prefix=key_prefix, filename=safe_name)

    if storage_backend() == "s3" and _s3_configured():
        client = _s3_client()
        try:
            client.put_object(
                Bucket=settings.s3_bucket,
                Key=key,
                Body=content,
                ContentType=mime,
                Metadata={"org-id": str(org_id)},
            )
        except Exception as exc:  # pragma: no cover - network dependent
            logger.exception("s3_upload_failed key=%s", key)
            raise StorageError(
                "Could not upload the document to object storage",
                status_code=502,
                code="STORAGE_UPLOAD_FAILED",
            ) from exc
        logger.info("storage_upload backend=s3 key=%s bytes=%s", key, len(content))
        return key

    target = local_file_path(key)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    logger.info("storage_upload backend=local key=%s bytes=%s", key, len(content))
    return key


async def read_file(storage_key: str) -> bytes:
    key = normalise_key(storage_key)
    if storage_backend() == "s3" and _s3_configured():
        client = _s3_client()
        try:
            response = client.get_object(Bucket=settings.s3_bucket, Key=key)
            return response["Body"].read()
        except Exception as exc:  # pragma: no cover - network dependent
            raise StorageError("Document not found", status_code=404, code="FILE_NOT_FOUND") from exc

    target = local_file_path(key)
    if not target.is_file():
        raise StorageError("Document not found", status_code=404, code="FILE_NOT_FOUND")
    return target.read_bytes()


async def get_download_url(
    storage_key: str, *, filename: str | None = None, expires_in: int | None = None
) -> str:
    key = normalise_key(storage_key)
    ttl = int(expires_in or PRESIGN_EXPIRES_SECONDS)
    if storage_backend() == "s3" and _s3_configured():
        client = _s3_client()
        params: dict[str, Any] = {"Bucket": settings.s3_bucket, "Key": key}
        if filename:
            safe_disp = sanitize_filename(filename)
            params["ResponseContentDisposition"] = f'attachment; filename="{safe_disp}"'
        try:
            return client.generate_presigned_url(
                "get_object",
                Params=params,
                ExpiresIn=ttl,  # noqa: S3 presign
            )
        except Exception as exc:  # pragma: no cover - network dependent
            raise StorageError(
                "Could not create a download link", status_code=502, code="STORAGE_PRESIGN_FAILED"
            ) from exc

    local_file_path(key)  # validates existence semantics on read
    return sign_local_url(key, filename=filename, expires_in=ttl)


async def delete_file(storage_key: str) -> None:
    key = normalise_key(storage_key)
    if storage_backend() == "s3" and _s3_configured():
        client = _s3_client()
        try:
            client.delete_object(Bucket=settings.s3_bucket, Key=key)
        except Exception:  # pragma: no cover - network dependent
            logger.exception("s3_delete_failed key=%s", key)
        return
    target = local_file_path(key)
    if target.is_file():
        os.remove(target)


def file_size(storage_key: str) -> int:
    if storage_backend() == "s3" and _s3_configured():  # pragma: no cover - network dependent
        client = _s3_client()
        head = client.head_object(Bucket=settings.s3_bucket, Key=normalise_key(storage_key))
        return int(head.get("ContentLength", 0))
    target = local_file_path(storage_key)
    return target.stat().st_size if target.is_file() else 0


__all__ = [
    "ALLOWED_EXTENSIONS",
    "ALLOWED_MIME_TYPES",
    "MAX_UPLOAD_BYTES",
    "PRESIGN_EXPIRES_SECONDS",
    "StorageError",
    "build_key",
    "delete_file",
    "file_size",
    "get_download_url",
    "local_file_path",
    "normalise_key",
    "read_file",
    "sign_local_url",
    "storage_backend",
    "upload_file",
    "validate_upload",
    "verify_local_url",
]
