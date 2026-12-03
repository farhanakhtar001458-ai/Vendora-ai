"""Turn-based conversation manager for the vendor leg and the buyer leg.

The manager is pure: it takes a :class:`CallContext` (facts the service has already
persisted) plus the latest utterance, and returns an :class:`AgentTurn` — what the AI
says next, the next stage, and any provider action to take.

Guardrails enforced here:

* The AI identifies itself as an AI in the first sentence of every leg.
* It only states facts present in the context. An optional LLM pass may rephrase a
  turn, but any reply containing a number that is not in the facts is rejected and the
  deterministic template is used instead — the AI cannot invent a price.
* The buyer is never connected to the vendor without an explicit, unambiguous approval.
* The AI never commits to an order, a purchase order, or a commercial promise.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from app.ai.llm_client import LLMError, complete_json, is_mock_mode
from app.config import settings
from app.voice.extraction import (
    FIELD_LABELS,
    REPORTED_FIELDS,
    detect_buyer_decision,
    detect_consent,
    detect_refusal,
    language_instruction,
    not_provided,
)

logger = logging.getLogger("vendora.voice.conversation")

# --------------------------------------------------------------------------- #
# Stages
# --------------------------------------------------------------------------- #


class VendorStage:
    DISCLOSURE = "DISCLOSURE"
    CONSENT = "CONSENT"
    REQUIREMENTS = "REQUIREMENTS"
    QUOTATION = "QUOTATION"
    CONFIRMATION = "CONFIRMATION"
    NEGOTIATION = "NEGOTIATION"
    HOLD_ANNOUNCEMENT = "HOLD_ANNOUNCEMENT"
    HOLD = "HOLD"
    ENDED = "ENDED"


class BuyerStage:
    DISCLOSURE = "DISCLOSURE"
    SUMMARY = "SUMMARY"
    DECISION = "DECISION"
    JOIN = "JOIN"
    ENDED = "ENDED"


#: Order in which missing quotation fields are asked for (two per turn).
ASK_ORDER: tuple[str, ...] = (
    "unit_price",
    "quantity",
    "gst_percent",
    "delivery_days",
    "payment_terms",
    "warranty_months",
    "freight_cost",
    "moq",
    "certification",
    "negotiable",
    "bulk_discount_available",
    "other_charges",
    "taxes_included",
)

MAX_VENDOR_TURNS = 16
MAX_CONFIRMATIONS = 2
MAX_DECISION_ATTEMPTS = 3
MAX_NEGOTIATION_ROUNDS = 2

_UNKNOWN_RE = re.compile(
    r"(?:don'?t\s+know|do\s+not\s+know|not\s+sure|nahi\s+pata|pata\s+nahi|not\s+available|can'?t\s+say|"
    r"will\s+confirm|confirm\s+later|abhi\s+nahi\s+bat|not\s+decided|no\s+idea|don'?t\s+have)",
    re.IGNORECASE,
)
_NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")

# --------------------------------------------------------------------------- #
# Context and turn
# --------------------------------------------------------------------------- #


@dataclass
class CallContext:
    """Everything the AI is allowed to say. Built by the service from the database."""

    agent_name: str
    language: str
    org_name: str
    item_name: str
    quantity: str
    unit: str
    specs: str | None = None
    deadline: str | None = None
    delivery_location: str | None = None
    requirements: dict[str, Any] = field(default_factory=dict)
    target_unit_price: Decimal | None = None
    vendor_name: str = ""
    vendor_contact: str | None = None
    buyer_name: str = "the buyer"
    recording_enabled: bool = False
    quotation: dict[str, Any] = field(default_factory=dict)
    #: field -> "verified" when backed by evidence, otherwise treated as a vendor claim.
    verified_fields: dict[str, str] = field(default_factory=dict)
    vendor_stage: str = VendorStage.DISCLOSURE
    buyer_stage: str = BuyerStage.DISCLOSURE
    asked_fields: list[str] = field(default_factory=list)
    unknown_fields: list[str] = field(default_factory=list)
    vendor_turns: int = 0
    buyer_turns: int = 0
    confirmations: int = 0
    negotiation_rounds: int = 0
    decision_attempts: int = 0
    recording_consent: bool | None = None
    max_negotiation_rounds: int = MAX_NEGOTIATION_ROUNDS

    def state(self) -> dict[str, Any]:
        return {
            "vendor_stage": self.vendor_stage,
            "buyer_stage": self.buyer_stage,
            "asked_fields": list(self.asked_fields),
            "unknown_fields": list(self.unknown_fields),
            "vendor_turns": self.vendor_turns,
            "buyer_turns": self.buyer_turns,
            "confirmations": self.confirmations,
            "negotiation_rounds": self.negotiation_rounds,
            "decision_attempts": self.decision_attempts,
            "recording_consent": self.recording_consent,
        }

    def load_state(self, state: dict[str, Any] | None) -> None:
        state = state or {}
        self.vendor_stage = state.get("vendor_stage", self.vendor_stage)
        self.buyer_stage = state.get("buyer_stage", self.buyer_stage)
        self.asked_fields = list(state.get("asked_fields") or [])
        self.unknown_fields = list(state.get("unknown_fields") or [])
        self.vendor_turns = int(state.get("vendor_turns") or 0)
        self.buyer_turns = int(state.get("buyer_turns") or 0)
        self.confirmations = int(state.get("confirmations") or 0)
        self.negotiation_rounds = int(state.get("negotiation_rounds") or 0)
        self.decision_attempts = int(state.get("decision_attempts") or 0)
        self.recording_consent = state.get("recording_consent")


@dataclass(slots=True)
class AgentTurn:
    say: str
    next_stage: str
    #: Provider action the service must perform after speaking.
    action: str | None = None  # HOLD | END | JOIN_CONFERENCE | RELEASE_VENDOR | START_RECORDING
    gather: bool = True
    end_call: bool = False
    reason: str | None = None


# --------------------------------------------------------------------------- #
# Formatting helpers
# --------------------------------------------------------------------------- #


def _money(value: Any) -> str:
    try:
        amount = Decimal(str(value))
    except Exception:  # noqa: BLE001 - defensive formatting
        return str(value)
    return f"₹{amount:,.2f}".rstrip("0").rstrip(".")


def _value_text(name: str, value: Any) -> str:
    if value is None:
        return "not provided"
    if name in {"unit_price", "freight_cost", "other_charges", "total_price"}:
        return _money(value)
    if name == "gst_percent":
        return f"{Decimal(str(value)).normalize():f}%"
    if name == "delivery_days":
        return f"{int(value)} days"
    if name == "warranty_months":
        return "no warranty" if int(value) == 0 else f"{int(value)} months"
    if name in {"negotiable", "bulk_discount_available"}:
        return "yes" if value else "no"
    if name == "taxes_included":
        return "taxes included" if value else "taxes extra"
    if name in {"quantity", "moq"}:
        return f"{Decimal(str(value)).normalize():f}"
    return str(value)


def quotation_lines(ctx: CallContext) -> list[str]:
    """Human-readable lines for every captured field, with claim/verified wording."""
    lines: list[str] = []
    for name in REPORTED_FIELDS:
        value = ctx.quotation.get(name)
        if value is None:
            continue
        status = "verified" if name in ctx.verified_fields else "as stated by the vendor, not verified"
        lines.append(f"{FIELD_LABELS[name]}: {_value_text(name, value)} ({status})")
    return lines


def buyer_summary(ctx: CallContext) -> str:
    """The spoken summary: what the vendor claimed, what is verified, what is missing."""
    parts = [f"Quotation from {ctx.vendor_name} for {ctx.quantity} {ctx.unit} of {ctx.item_name}."]
    lines = quotation_lines(ctx)
    if lines:
        parts.append("; ".join(lines) + ".")
    else:
        parts.append("The vendor did not provide commercial details on the call.")
    missing = not_provided(ctx.quotation)
    if missing:
        parts.append("Not provided: " + ", ".join(FIELD_LABELS[name] for name in missing) + ".")
    if ctx.verified_fields:
        verified = ", ".join(FIELD_LABELS.get(name, name) for name in ctx.verified_fields)
        parts.append(f"Verified: {verified}.")
    total = ctx.quotation.get("known_total")
    if total is not None:
        parts.append(f"Known total: {_money(total)}. This excludes anything not provided.")
    else:
        parts.append("A total cannot be calculated because some cost components were not provided.")
    parts.append("This is a verbal quotation, not a confirmed order.")
    text = " ".join(parts)
    limit = settings.voice_buyer_summary_max_chars
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


# --------------------------------------------------------------------------- #
# Templates (English, Hindi, Hinglish)
# --------------------------------------------------------------------------- #

_T: dict[str, dict[str, str]] = {
    "en-IN": {
        "vendor_disclosure": (
            "Hello, I am {agent}, an AI procurement assistant from {org}. I am an AI, not a human. "
            "Am I speaking with {vendor}?{consent}"
        ),
        "consent_question": " This call may be recorded for audit and quality purposes. Do I have your permission to record?",
        "requirements": (
            "We have a requirement for {qty} {unit} of {item}.{specs}{deadline}{location} "
            "Can you supply this? Please share your best unit price, GST, delivery time, warranty and payment terms."
        ),
        "ask_fields": "Thank you. Could you also tell me {fields}?",
        "ask_fields_more": "Thank you. I still need {fields}. If you do not have a figure, please say so.",
        "unknown_ack": "Noted, I will mark that as not provided.",
        "confirm": (
            "Let me confirm what I have recorded. {summary} Is this correct? Please say yes, or tell me what to change."
        ),
        "negotiate_target": (
            "The buyer's target is {target} per {unit}. Can you improve the unit price? I am only exploring options; "
            "this is not an order."
        ),
        "negotiate_generic": (
            "Can you offer a better price for this quantity, or a bulk discount? I am only exploring options; "
            "this is not an order."
        ),
        "negotiation_done": "Thank you. I have noted your best offer.",
        "hold_announcement": (
            "Thank you. Please stay on the line. I will now speak with the buyer and come back to you. "
            "You will be placed on hold, and you will not be disconnected."
        ),
        "hold_reminder": "Thank you for holding. I am still speaking with the buyer and will be with you shortly.",
        "vendor_declined": "Understood. Thank you for your time. We will not call again for this requirement.",
        "release_callback": "Thank you for holding. The buyer is not available right now. We will call you back. Goodbye.",
        "release_declined": "Thank you for holding. The buyer has decided not to proceed at this time. Thank you. Goodbye.",
        "buyer_disclosure": (
            "Hello {buyer}, I am {agent}, an AI procurement assistant from {org}. I am an AI, not a human. "
            "I have just spoken with {vendor} about {qty} {unit} of {item}."
        ),
        "buyer_decision": (
            "Would you like me to connect you with the vendor now? Please say approve to join the call, "
            "decline, or call later."
        ),
        "buyer_repeat": "I did not catch a clear answer. Please say approve to join the vendor, decline, or call later.",
        "buyer_approved": "Thank you. Connecting you with the vendor now. The AI will stay on the line, muted.",
        "buyer_declined": "Understood. I will not connect the call. Thank you.",
        "buyer_later": "Understood. I will arrange a callback. Thank you.",
        "conference_open": "The buyer and the vendor are now connected. I am on the line, muted. Please go ahead.",
    },
    "hi-IN": {
        "vendor_disclosure": (
            "नमस्ते, मैं {agent} हूँ, {org} का AI खरीद सहायक। मैं इंसान नहीं, एक AI हूँ। क्या मैं {vendor} से बात कर रहा हूँ?{consent}"
        ),
        "consent_question": " यह कॉल ऑडिट और गुणवत्ता के लिए रिकॉर्ड की जा सकती है। क्या मैं रिकॉर्ड कर सकता हूँ?",
        "requirements": (
            "हमें {item} की {qty} {unit} चाहिए।{specs}{deadline}{location} क्या आप दे सकते हैं? कृपया अपना सबसे अच्छा "
            "यूनिट मूल्य, GST, डिलीवरी समय, वारंटी और भुगतान शर्तें बताइए।"
        ),
        "ask_fields": "धन्यवाद। क्या आप {fields} भी बता सकते हैं?",
        "ask_fields_more": "धन्यवाद। मुझे अभी {fields} चाहिए। अगर जानकारी नहीं है तो कृपया बता दीजिए।",
        "unknown_ack": "ठीक है, मैं इसे 'उपलब्ध नहीं' दर्ज कर लेता हूँ।",
        "confirm": "मैं जो दर्ज किया है वह दोहराता हूँ। {summary} क्या यह सही है? हाँ कहिए, या बताइए क्या बदलना है।",
        "negotiate_target": "खरीदार का लक्ष्य {unit} प्रति {target} है। क्या आप यूनिट मूल्य में सुधार कर सकते हैं? यह केवल जानकारी के लिए है, ऑर्डर नहीं।",
        "negotiate_generic": "क्या इस मात्रा के लिए बेहतर मूल्य या बल्क डिस्काउंट दे सकते हैं? यह केवल जानकारी के लिए है, ऑर्डर नहीं।",
        "negotiation_done": "धन्यवाद। मैं आपका सबसे अच्छा प्रस्ताव नोट कर लिया है।",
        "hold_announcement": "धन्यवाद। कृपया लाइन पर रहिए। मैं अब खरीदार से बात करके वापस आता हूँ। आपको होल्ड पर रखा जाएगा, कॉल काटा नहीं जाएगा।",
        "hold_reminder": "होल्ड करने के लिए धन्यवाद। मैं अभी खरीदार से बात कर रहा हूँ।",
        "vendor_declined": "समझ गया। आपके समय के लिए धन्यवाद। हम इस आवश्यकता के लिए दोबारा कॉल नहीं करेंगे।",
        "release_callback": "होल्ड करने के लिए धन्यवाद। खरीदार अभी उपलब्ध नहीं हैं। हम आपको वापस कॉल करेंगे। नमस्कार।",
        "release_declined": "होल्ड करने के लिए धन्यवाद। खरीदार अभी आगे नहीं बढ़ना चाहते। धन्यवाद। नमस्कार।",
        "buyer_disclosure": "नमस्ते {buyer}, मैं {agent} हूँ, {org} का AI खरीद सहायक। मैं इंसान नहीं, एक AI हूँ। मैंने {item} की {qty} {unit} के लिए {vendor} से बात की है।",
        "buyer_decision": "क्या मैं आपको अभी विक्रेता से जोड़ दूँ? जुड़ने के लिए 'मंज़ूर' कहिए, या 'मना' या 'बाद में कॉल' कहिए।",
        "buyer_repeat": "मुझे स्पष्ट उत्तर नहीं मिला। कृपया 'मंज़ूर', 'मना' या 'बाद में कॉल' कहिए।",
        "buyer_approved": "धन्यवाद। मैं आपको अभी विक्रेता से जोड़ रहा हूँ। AI लाइन पर म्यूट रहेगा।",
        "buyer_declined": "समझ गया। मैं कॉल नहीं जोड़ूँगा। धन्यवाद।",
        "buyer_later": "समझ गया। मैं कॉलबैक की व्यवस्था करूँगा। धन्यवाद।",
        "conference_open": "खरीदार और विक्रेता अब जुड़े हैं। मैं लाइन पर म्यूट हूँ। कृपया बात शुरू कीजिए।",
    },
    "hinglish": {
        "vendor_disclosure": (
            "Namaste, main {agent} hoon, {org} ka AI procurement assistant. Main insaan nahi, ek AI hoon. "
            "Kya main {vendor} se baat kar raha hoon?{consent}"
        ),
        "consent_question": " Yeh call audit aur quality ke liye record ki ja sakti hai. Kya main record kar sakta hoon?",
        "requirements": (
            "Humein {item} ki {qty} {unit} chahiye.{specs}{deadline}{location} Kya aap de sakte hain? Kripya apna best "
            "unit price, GST, delivery time, warranty aur payment terms batayein."
        ),
        "ask_fields": "Dhanyavaad. Kya aap {fields} bhi bata sakte hain?",
        "ask_fields_more": "Dhanyavaad. Mujhe abhi {fields} chahiye. Agar figure nahi hai toh kripya bata dijiye.",
        "unknown_ack": "Theek hai, main ise 'not provided' mark kar deta hoon.",
        "confirm": "Main jo record kiya hai woh dohrata hoon. {summary} Kya yeh sahi hai? Haan kahiye, ya batayein kya badalna hai.",
        "negotiate_target": "Buyer ka target {unit} ke liye {target} hai. Kya aap unit price mein sudhaar kar sakte hain? Yeh sirf exploring ke liye hai, order nahi.",
        "negotiate_generic": "Kya aap is quantity ke liye better price ya bulk discount de sakte hain? Yeh sirf exploring ke liye hai, order nahi.",
        "negotiation_done": "Dhanyavaad. Maine aapka best offer note kar liya hai.",
        "hold_announcement": "Dhanyavaad. Kripya line par rahiye. Main ab buyer se baat karke wapas aata hoon. Aapko hold par rakha jayega, call nahi kategi.",
        "hold_reminder": "Hold karne ke liye dhanyavaad. Main abhi buyer se baat kar raha hoon.",
        "vendor_declined": "Samajh gaya. Aapke samay ke liye dhanyavaad. Hum is requirement ke liye dobara call nahi karenge.",
        "release_callback": "Hold karne ke liye dhanyavaad. Buyer abhi available nahi hain. Hum aapko wapas call karenge. Namaste.",
        "release_declined": "Hold karne ke liye dhanyavaad. Buyer abhi aage nahi badhna chahte. Dhanyavaad. Namaste.",
        "buyer_disclosure": "Namaste {buyer}, main {agent} hoon, {org} ka AI procurement assistant. Main insaan nahi, ek AI hoon. Maine {item} ki {qty} {unit} ke liye {vendor} se baat ki hai.",
        "buyer_decision": "Kya main aapko abhi vendor se connect kar doon? Judne ke liye 'approve' kahiye, ya 'decline' ya 'call later' kahiye.",
        "buyer_repeat": "Mujhe clear answer nahi mila. Kripya 'approve', 'decline' ya 'call later' kahiye.",
        "buyer_approved": "Dhanyavaad. Main aapko abhi vendor se connect kar raha hoon. AI line par muted rahega.",
        "buyer_declined": "Samajh gaya. Main call connect nahi karunga. Dhanyavaad.",
        "buyer_later": "Samajh gaya. Main callback ki vyavastha karunga. Dhanyavaad.",
        "conference_open": "Buyer aur vendor ab connected hain. Main line par muted hoon. Kripya baat shuru kijiye.",
    },
}


def _t(ctx: CallContext, key: str) -> str:
    table = _T.get(ctx.language) or _T["en-IN"]
    return table.get(key) or _T["en-IN"][key]


def _specs(ctx: CallContext) -> str:
    return f" Specification: {ctx.specs}." if ctx.specs else ""


def _deadline(ctx: CallContext) -> str:
    return f" Delivery is needed by {ctx.deadline}." if ctx.deadline else ""


def _location(ctx: CallContext) -> str:
    return f" Delivery location: {ctx.delivery_location}." if ctx.delivery_location else ""


def _fields_phrase(ctx: CallContext, names: list[str]) -> str:
    labels = [FIELD_LABELS[name] for name in names]
    if len(labels) == 1:
        return labels[0]
    return ", ".join(labels[:-1]) + " and " + labels[-1]


# --------------------------------------------------------------------------- #
# LLM rephrasing with a number guard
# --------------------------------------------------------------------------- #


def _numbers(text: str) -> set[str]:
    return {m.group(0).replace(",", "") for m in _NUMBER_RE.finditer(text)}


def _allowed_numbers(ctx: CallContext, *extra: str) -> set[str]:
    allowed: set[str] = set()
    blobs: list[str] = [ctx.quantity, ctx.unit, ctx.item_name, ctx.specs or "", ctx.deadline or "", ctx.vendor_name]
    for value in ctx.quotation.values():
        blobs.append(str(value))
    if ctx.target_unit_price is not None:
        blobs.append(str(ctx.target_unit_price))
    blobs.extend(extra)
    for blob in blobs:
        allowed |= _numbers(blob)
    # Spoken forms of small integers and dates are fine in any wording.
    allowed |= {str(n) for n in range(0, 32)}
    allowed |= {str(n) for n in range(1000, 2100, 1000)}
    return allowed


_LLM_SYSTEM = (
    "You are a procurement voice agent. Rewrite the given line so it sounds natural when spoken, in the "
    "requested language. Rules: keep every fact exactly as given; never add a number, price, date, percentage "
    "or commitment that is not in the line; never promise an order or a purchase order; keep the AI "
    "self-identification if the line contains it; answer with JSON {\"say\": \"...\"} and nothing else."
)


async def _rephrase(ctx: CallContext, template: str, *, extra_allowed: str = "") -> str:
    """Optionally polish a template with the LLM; fall back to the template on any risk."""
    if is_mock_mode() or not template.strip():
        return template
    try:
        completion = await complete_json(
            system_prompt=f"{_LLM_SYSTEM}\n{language_instruction(ctx.language)}",
            user_prompt=template,
            schema_hint='{"say": "string"}',
            mock_payload={"say": template},
        )
    except LLMError as exc:
        logger.warning("voice_rephrase_failed: %s", exc)
        return template
    say = completion.payload.get("say") if isinstance(completion.payload, dict) else None
    if not isinstance(say, str) or not say.strip() or len(say) > len(template) * 2 + 200:
        return template
    if not _numbers(say) <= _allowed_numbers(ctx, template, extra_allowed):
        logger.info("voice_rephrase_rejected reason=unexpected_number")
        return template
    return say.strip()


# --------------------------------------------------------------------------- #
# Manager
# --------------------------------------------------------------------------- #


class ConversationManager:
    """Stateless turn logic for both legs of a voice procurement call."""

    # --- vendor leg -------------------------------------------------------
    async def opening_vendor(self, ctx: CallContext) -> AgentTurn:
        ctx.vendor_stage = VendorStage.DISCLOSURE
        consent = _t(ctx, "consent_question") if ctx.recording_enabled else ""
        text = _t(ctx, "vendor_disclosure").format(
            agent=ctx.agent_name, org=ctx.org_name, vendor=ctx.vendor_name, consent=consent
        )
        next_stage = VendorStage.CONSENT if ctx.recording_enabled else VendorStage.REQUIREMENTS
        ctx.vendor_stage = next_stage
        return AgentTurn(say=await _rephrase(ctx, text), next_stage=next_stage)

    async def handle_vendor(self, ctx: CallContext, text: str) -> AgentTurn:
        """Process one vendor utterance and return the AI's next turn."""
        turn = await self._vendor_turn(ctx, text)
        ctx.vendor_stage = turn.next_stage
        return turn

    async def _vendor_turn(self, ctx: CallContext, text: str) -> AgentTurn:
        ctx.vendor_turns += 1
        stage = ctx.vendor_stage

        if detect_refusal(text):
            ctx.vendor_stage = VendorStage.ENDED
            return AgentTurn(
                say=await _rephrase(ctx, _t(ctx, "vendor_declined")),
                next_stage=VendorStage.ENDED,
                action="END",
                gather=False,
                end_call=True,
                reason="vendor_declined",
            )

        if stage == VendorStage.HOLD:
            return AgentTurn(
                say=await _rephrase(ctx, _t(ctx, "hold_reminder")),
                next_stage=VendorStage.HOLD,
                gather=False,
            )

        if stage == VendorStage.CONSENT:
            consent = detect_consent(text)
            ctx.recording_consent = consent
            action = "START_RECORDING" if consent is True and ctx.recording_enabled else None
            turn = await self._requirements_turn(ctx)
            turn.action = action
            return turn

        if stage in {VendorStage.DISCLOSURE, VendorStage.REQUIREMENTS}:
            return await self._requirements_turn(ctx)

        if stage == VendorStage.QUOTATION:
            return await self._quotation_turn(ctx, text)

        if stage == VendorStage.CONFIRMATION:
            return await self._confirmation_turn(ctx, text)

        if stage == VendorStage.NEGOTIATION:
            return await self._negotiation_turn(ctx, text)

        if stage == VendorStage.HOLD_ANNOUNCEMENT:
            ctx.vendor_stage = VendorStage.HOLD
            return AgentTurn(say=_t(ctx, "hold_reminder"), next_stage=VendorStage.HOLD, gather=False)

        return AgentTurn(say=_t(ctx, "hold_reminder"), next_stage=stage, gather=False)

    async def _requirements_turn(self, ctx: CallContext) -> AgentTurn:
        text = _t(ctx, "requirements").format(
            item=ctx.item_name,
            qty=ctx.quantity,
            unit=ctx.unit,
            specs=_specs(ctx),
            deadline=_deadline(ctx),
            location=_location(ctx),
        )
        return AgentTurn(say=await _rephrase(ctx, text), next_stage=VendorStage.QUOTATION)

    def _missing_fields(self, ctx: CallContext) -> list[str]:
        return [
            name
            for name in ASK_ORDER
            if ctx.quotation.get(name) is None and name not in ctx.asked_fields
        ]

    async def _quotation_turn(self, ctx: CallContext, text: str) -> AgentTurn:
        said_unknown = bool(_UNKNOWN_RE.search(text))
        missing = self._missing_fields(ctx)
        if said_unknown and missing:
            # The vendor cannot state the fields just asked for: mark them, never guess.
            for name in missing[:2]:
                ctx.asked_fields.append(name)
                ctx.unknown_fields.append(name)
            prefix = _t(ctx, "unknown_ack") + " "
        else:
            prefix = ""

        if ctx.vendor_turns >= MAX_VENDOR_TURNS:
            return await self._confirmation_turn(ctx, text, entering=True)

        missing = self._missing_fields(ctx)
        if missing:
            batch = missing[:2]
            for name in batch:
                ctx.asked_fields.append(name)
            more = len(missing) > 2 or ctx.vendor_turns > 3
            template = _t(ctx, "ask_fields_more" if more else "ask_fields")
            say = prefix + template.format(fields=_fields_phrase(ctx, batch))
            return AgentTurn(say=await _rephrase(ctx, say), next_stage=VendorStage.QUOTATION)
        return await self._confirmation_turn(ctx, text, entering=True)

    async def _confirmation_turn(self, ctx: CallContext, text: str, *, entering: bool = False) -> AgentTurn:
        """Read the captured quotation back; a correction is picked up by extraction."""
        if not entering and detect_consent(text) is True:
            return await self._negotiation_turn(ctx, text)
        ctx.confirmations += 1
        if ctx.confirmations > MAX_CONFIRMATIONS:
            return await self._negotiation_turn(ctx, text)
        summary = "; ".join(quotation_lines(ctx)) or "no commercial details yet"
        missing = not_provided(ctx.quotation)
        if missing:
            summary += ". Not provided: " + ", ".join(FIELD_LABELS[name] for name in missing)
        say = _t(ctx, "confirm").format(summary=summary)
        return AgentTurn(say=await _rephrase(ctx, say), next_stage=VendorStage.CONFIRMATION)

    def _negotiation_prompt(self, ctx: CallContext) -> str:
        price = ctx.quotation.get("unit_price")
        if ctx.target_unit_price is not None and price is not None and Decimal(str(price)) > Decimal(str(ctx.target_unit_price)):
            return _t(ctx, "negotiate_target").format(target=_money(ctx.target_unit_price), unit=ctx.unit)
        return _t(ctx, "negotiate_generic")

    async def _negotiation_turn(self, ctx: CallContext, text: str) -> AgentTurn:
        if ctx.negotiation_rounds >= ctx.max_negotiation_rounds:
            return await self._hold_announcement(ctx)
        ctx.negotiation_rounds += 1
        prompt = self._negotiation_prompt(ctx)
        return AgentTurn(say=await _rephrase(ctx, prompt), next_stage=VendorStage.NEGOTIATION)

    async def _hold_announcement(self, ctx: CallContext) -> AgentTurn:
        ctx.vendor_stage = VendorStage.HOLD_ANNOUNCEMENT
        return AgentTurn(
            say=await _rephrase(ctx, _t(ctx, "hold_announcement")),
            next_stage=VendorStage.HOLD,
            action="HOLD",
            gather=False,
        )

    async def finish_vendor(self, ctx: CallContext) -> AgentTurn:
        """Close the negotiation (turn cap or vendor says nothing more) and go to hold."""
        return await self._hold_announcement(ctx)

    # --- buyer leg --------------------------------------------------------
    async def opening_buyer(self, ctx: CallContext) -> AgentTurn:
        """Disclosure, quotation summary and the decision question in a single turn.

        The stage is already DECISION when this returns: the buyer's very next words are
        their decision and must never be swallowed as a greeting.
        """
        ctx.buyer_stage = BuyerStage.DECISION
        text = _t(ctx, "buyer_disclosure").format(
            buyer=ctx.buyer_name,
            agent=ctx.agent_name,
            org=ctx.org_name,
            vendor=ctx.vendor_name,
            item=ctx.item_name,
            qty=ctx.quantity,
            unit=ctx.unit,
        )
        summary = buyer_summary(ctx)
        say = f"{text} {summary} {_t(ctx, 'buyer_decision')}"
        return AgentTurn(say=await _rephrase(ctx, say, extra_allowed=summary), next_stage=BuyerStage.DECISION)

    async def handle_buyer(self, ctx: CallContext, text: str) -> AgentTurn:
        turn = await self._buyer_turn(ctx, text)
        ctx.buyer_stage = turn.next_stage
        return turn

    async def _buyer_turn(self, ctx: CallContext, text: str) -> AgentTurn:
        ctx.buyer_turns += 1
        stage = ctx.buyer_stage

        if stage in {BuyerStage.DISCLOSURE, BuyerStage.SUMMARY}:
            summary = buyer_summary(ctx)
            say = f"{summary} {_t(ctx, 'buyer_decision')}"
            ctx.buyer_stage = BuyerStage.DECISION
            return AgentTurn(say=await _rephrase(ctx, say, extra_allowed=summary), next_stage=BuyerStage.DECISION)

        if stage == BuyerStage.DECISION:
            decision = detect_buyer_decision(text)
            if decision == "APPROVED":
                ctx.buyer_stage = BuyerStage.JOIN
                return AgentTurn(
                    say=await _rephrase(ctx, _t(ctx, "buyer_approved")),
                    next_stage=BuyerStage.JOIN,
                    action="JOIN_CONFERENCE",
                    gather=False,
                    reason="buyer_approved",
                )
            if decision == "DECLINED":
                ctx.buyer_stage = BuyerStage.ENDED
                return AgentTurn(
                    say=await _rephrase(ctx, _t(ctx, "buyer_declined")),
                    next_stage=BuyerStage.ENDED,
                    action="RELEASE_VENDOR",
                    gather=False,
                    end_call=True,
                    reason="buyer_declined",
                )
            if decision == "CALL_LATER":
                ctx.buyer_stage = BuyerStage.ENDED
                return AgentTurn(
                    say=await _rephrase(ctx, _t(ctx, "buyer_later")),
                    next_stage=BuyerStage.ENDED,
                    action="RELEASE_VENDOR",
                    gather=False,
                    end_call=True,
                    reason="buyer_call_later",
                )
            ctx.decision_attempts += 1
            if ctx.decision_attempts >= MAX_DECISION_ATTEMPTS:
                # No clear approval: never connect. Fall back to a callback.
                ctx.buyer_stage = BuyerStage.ENDED
                return AgentTurn(
                    say=await _rephrase(ctx, _t(ctx, "buyer_later")),
                    next_stage=BuyerStage.ENDED,
                    action="RELEASE_VENDOR",
                    gather=False,
                    end_call=True,
                    reason="buyer_no_clear_decision",
                )
            return AgentTurn(
                say=await _rephrase(ctx, _t(ctx, "buyer_repeat")), next_stage=BuyerStage.DECISION
            )

        return AgentTurn(say=_t(ctx, "buyer_later"), next_stage=BuyerStage.ENDED, gather=False, end_call=True)

    # --- shared announcements --------------------------------------------
    async def release_vendor(self, ctx: CallContext, *, reason: str) -> AgentTurn:
        key = "release_declined" if reason == "buyer_declined" else "release_callback"
        return AgentTurn(say=await _rephrase(ctx, _t(ctx, key)), next_stage=VendorStage.ENDED, gather=False, end_call=True)

    async def conference_opening(self, ctx: CallContext) -> AgentTurn:
        return AgentTurn(say=await _rephrase(ctx, _t(ctx, "conference_open")), next_stage=ctx.buyer_stage, gather=False)


__all__ = [
    "ASK_ORDER",
    "AgentTurn",
    "BuyerStage",
    "CallContext",
    "ConversationManager",
    "MAX_DECISION_ATTEMPTS",
    "MAX_NEGOTIATION_ROUNDS",
    "MAX_VENDOR_TURNS",
    "VendorStage",
    "buyer_summary",
    "quotation_lines",
]
