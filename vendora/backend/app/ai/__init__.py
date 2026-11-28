"""Vendora AI layer: LLM client, quote parser and negotiation drafting.

Import-safe: importing `app.ai` never performs network calls and never requires
provider credentials (mock mode is the default).
"""

from app.ai.llm_client import LLMError, LLMResult, complete_json, is_mock_mode
from app.ai.negotiation_agent import (
    NegotiationMessage,
    draft_counter_offer,
    fallback_counter_offer,
    redact_competitor_names,
)
from app.ai.quote_parser import (
    ParsedQuote,
    UnsupportedDocumentError,
    evaluate_anomalies,
    parse_quote,
)

__all__ = [
    "LLMError",
    "LLMResult",
    "NegotiationMessage",
    "ParsedQuote",
    "UnsupportedDocumentError",
    "complete_json",
    "draft_counter_offer",
    "evaluate_anomalies",
    "fallback_counter_offer",
    "is_mock_mode",
    "parse_quote",
    "redact_competitor_names",
]
