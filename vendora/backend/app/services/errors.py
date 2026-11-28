"""Typed HTTP errors carrying a machine-readable `code`.

`app/main.py` registers an exception handler that renders these (and plain
`HTTPException`s) as the contract's error envelope:

    {"detail": str, "code": str, "fields": {field: message} | null}
"""

from __future__ import annotations

from typing import Any


class VendoraHTTPError(Exception):
    """Raised by services/routers; converted to the standard error envelope."""

    def __init__(
        self,
        status_code: int,
        detail: str,
        *,
        code: str = "REQUEST_FAILED",
        fields: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.code = code
        self.fields = fields
        self.headers = headers or {}

    def to_envelope(self) -> dict[str, Any]:
        return {"detail": self.detail, "code": self.code, "fields": self.fields}


# Common constructors -------------------------------------------------------
def not_found(entity: str = "Resource", code: str | None = None) -> VendoraHTTPError:
    return VendoraHTTPError(404, f"{entity} not found", code=code or f"{entity.upper()}_NOT_FOUND")


def forbidden(detail: str, code: str = "FORBIDDEN") -> VendoraHTTPError:
    return VendoraHTTPError(403, detail, code=code)


def bad_request(detail: str, code: str = "BAD_REQUEST") -> VendoraHTTPError:
    return VendoraHTTPError(400, detail, code=code)


def conflict(detail: str, code: str = "CONFLICT") -> VendoraHTTPError:
    return VendoraHTTPError(409, detail, code=code)


def unprocessable(
    detail: str, fields: dict[str, str] | None = None, code: str = "VALIDATION_ERROR"
) -> VendoraHTTPError:
    return VendoraHTTPError(422, detail, code=code, fields=fields)


def service_unavailable(detail: str, code: str = "SERVICE_UNAVAILABLE") -> VendoraHTTPError:
    return VendoraHTTPError(503, detail, code=code)
