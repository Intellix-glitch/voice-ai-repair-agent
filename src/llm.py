"""LangChain model/prompt/structured-output wrapper with offline fallback.

When a provider key is set (OPENAI_API_KEY, GOOGLE_API_KEY/GEMINI_API_KEY or
GROQ_API_KEY), extract_details uses the matching LangChain chat model with
with_structured_output(ExtractedDetails). Otherwise it falls back to the
deterministic NLU rules in src/nlu.py.
"""
from __future__ import annotations

import src.config as config
from src.models import ExtractedDetails
from src.nlu import extract_details as heuristic_extract

_DETAIL_PROMPT_TEXT = (
    "You extract structured visit details from a customer's reply on a repair-service confirmation call.\n"
    "The reply may be English, Hindi (Devanagari) or Hinglish free text/speech.\n"
    "Rules:\n"
    "- appliance_problem: short English label 'appliance symptom', even for a Hindi reply "
    "(e.g. 'refrigerator not cooling'). Never copy the customer's words in Hindi.\n"
    "- address_landmark: nearby landmark exactly as described by the customer.\n"
    "- preferred_slot: map a clear time with confidence=high to S1=09:00-11:00, S2=11:00-13:00, "
    "S3=14:00-16:00, S4=16:00-18:00.\n"
    "- If the time is vague/hedged ('after lunch, maybe', 'sometime'), set preferred_slot=null and confidence=low.\n"
    "- urgency=urgent for burning smell, smoke, sparks, gas leak, electric shock or fire.\n"
    "- do_not_call=true for any request to stop calling; wants_cancel=true for refusal/cancellation ('I will not be home').\n"
    "- question: fill only if the customer asks a general FAQ/price question that needs the knowledge base.\n"
    "- preferred_slot_text keeps the customer's own words about time.\n"
    "Customer reply:\n{message}"
)


def llm_enabled() -> bool:
    return config.llm_enabled()


def build_chat_model():
    """Create the configured LangChain chat model (OpenAI, Google Gemini or Groq)."""
    provider = config.llm_provider()
    api_key = config.llm_api_key(provider)
    if not api_key:
        raise RuntimeError(
            f"No API key found for LLM provider '{provider}'. Set LLM_PROVIDER and its key in .env."
        )
    model = config.llm_model(provider)
    if provider == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(model=model, temperature=0, api_key=api_key)
    if provider == "google_genai":
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI
        except ImportError as exc:
            raise RuntimeError("Install langchain-google-genai (see requirements.txt)") from exc

        return ChatGoogleGenerativeAI(model=model, temperature=0, google_api_key=api_key)
    if provider == "groq":
        try:
            from langchain_groq import ChatGroq
        except ImportError as exc:
            raise RuntimeError("Install langchain-groq (see requirements.txt)") from exc

        return ChatGroq(model=model, temperature=0, api_key=api_key)
    raise RuntimeError(f"Unsupported LLM_PROVIDER '{provider}'. Use openai, google_genai or groq.")


def _build_extraction_chain():
    from langchain_core.prompts import ChatPromptTemplate

    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", _DETAIL_PROMPT_TEXT),
            ("human", "customer_id={customer_id}\nvisit_id={visit_id}\nreply={message}"),
        ]
    )
    chain = prompt | build_chat_model().with_structured_output(ExtractedDetails)
    return chain.with_config(run_name="extract_details", tags=["langchain", "structured_output"])


_chain = None
_chain_key: tuple[str, str, str] | None = None


def _reconcile(message: str, result: ExtractedDetails, customer_id: str, visit_id: str | None) -> ExtractedDetails:
    """Keep the LLM's semantic flags, but use the deterministic NLU for the
    fields that must be stable (language, canonical problem label, slot, landmark).

    The LLM may copy a Hindi problem sentence or miss a clear time phrase, so the
    rule-based values win when they find something.
    """
    rule = heuristic_extract(message, customer_id, visit_id)
    result.customer_id = customer_id
    result.visit_id = visit_id
    result.language = rule.language
    if rule.appliance_problem:
        result.appliance_problem = rule.appliance_problem
    if rule.address_landmark:
        result.address_landmark = rule.address_landmark
    if rule.preferred_slot_confidence != "none":
        result.preferred_slot = rule.preferred_slot
        result.preferred_slot_confidence = rule.preferred_slot_confidence
        result.preferred_slot_text = rule.preferred_slot_text or result.preferred_slot_text
    # Guardrail flags must never be lost by the model.
    result.do_not_call = result.do_not_call or rule.do_not_call
    result.wants_cancel = result.wants_cancel or rule.wants_cancel
    result.question = result.question or rule.question
    if rule.urgency == "urgent":
        result.urgency = "urgent"
        result.urgency_reason = result.urgency_reason or rule.urgency_reason
    return result


def extract_details(message: str, customer_id: str, visit_id: str | None = None) -> tuple[ExtractedDetails, str]:
    """Return (ExtractedDetails, engine_used). Falls back to offline heuristics on error."""
    global _chain, _chain_key
    provider = config.llm_provider()
    cache_key = (provider, config.llm_model(provider), config.llm_api_key(provider) or "")
    if llm_enabled():
        try:
            if _chain is None or _chain_key != cache_key:
                _chain = _build_extraction_chain()
                _chain_key = cache_key
            result: ExtractedDetails = _chain.invoke(
                {"message": message, "customer_id": customer_id, "visit_id": visit_id}
            )
            result = _reconcile(message, result, customer_id, visit_id)
            return result, config.llm_engine_name(provider)
        except Exception as exc:  # pragma: no cover - requires API key / network
            print(f"[warn] LangChain extraction failed ({exc}); using offline NLU")
    return heuristic_extract(message, customer_id, visit_id), "offline_nlu"
