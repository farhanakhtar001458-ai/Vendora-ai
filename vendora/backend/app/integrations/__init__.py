"""Outbound messaging and inbound webhook integrations.

Every provider degrades to a deterministic mock when `MOCK_EXTERNAL=true`, so the
whole procurement flow runs offline.
"""

from app.integrations.email_client import SendResult, send_email
from app.integrations.whatsapp_client import (
    normalise_phone,
    send_whatsapp,
    verify_challenge,
    verify_webhook_signature,
)

__all__ = [
    "SendResult",
    "normalise_phone",
    "send_email",
    "send_whatsapp",
    "verify_challenge",
    "verify_webhook_signature",
]
