"""AI voice procurement engine.

Layout:

* ``telephony`` — provider adapters (mock / twilio / exotel) behind one interface.
* ``extraction`` — quotation facts, consent and decision detection from speech.
* ``conversation`` — the turn-based conversation manager (vendor leg and buyer leg).
* ``comparison`` — transparent, configurable comparison of voice quotations.
* ``discovery`` — vendor discovery and scoring for a campaign.
* ``speech`` — STT/TTS adapters used by the media-stream transport.
* ``stream`` — WebSocket media-stream handler (AgentStream / Twilio Media Streams).
"""

from __future__ import annotations

__all__ = ["comparison", "conversation", "discovery", "extraction", "speech", "stream", "telephony"]
