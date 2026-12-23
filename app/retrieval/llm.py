from __future__ import annotations

import time

from langchain_core.language_models.chat_models import BaseChatModel

from app.api.schemas import ChatResponse, Citation
from app.core.config import get_settings


SYSTEM_PROMPT = """You are a nutrition research assistant.
Answer using ONLY the evidence provided.

Rules:
- Do not fabricate references, studies, facts, or citations.
- Separate claims by evidence type: Owner framework, PubMed/external research, Expert/social (if provided).
- If evidence is missing or incomplete, say so clearly.
- If evidence conflicts, explain the conflict.
- Do not give medical advice. Include a brief non-medical-advice note in plain language.
- Prefer concise, practical explanations grounded in the cited evidence."""


def _extract_text(content) -> str:
    """Normalize chat-model content into plain text across provider SDKs.

    Some SDKs return a list of content blocks (text/thinking/etc.) instead of a
    string; only text blocks belong in the answer.
    """
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                if block.get("type") == "text" or "text" in block:
                    parts.append(str(block.get("text", "")))
            elif hasattr(block, "type") and getattr(block, "type") == "text":
                parts.append(str(getattr(block, "text", "")))
            elif hasattr(block, "text"):
                parts.append(str(block.text))
        return "".join(parts)
    return str(content)


def _format_evidence(chunks, pubmed_articles) -> str:
    parts: list[str] = []
    if chunks:
        lines = []
        for chunk in chunks:
            ref = (chunk.metadata_json or {}).get("reference") or f"{chunk.source_id}#chunk-{chunk.chunk_index}"
            title = (chunk.metadata_json or {}).get("title") or "Owner Nutrition Framework"
            url = (chunk.metadata_json or {}).get("url") or ""
            lines.append(f"[{ref}] {title} {url}\n{chunk.text}")
        parts.append("OWNER FRAMEWORK EVIDENCE:\n" + "\n\n".join(lines))
    if pubmed_articles:
        lines = []
        for a in pubmed_articles:
            authors = ", ".join(a.authors[:3]) if a.authors else "Unknown authors"
            lines.append(f"[{a.reference}] {a.title} | {authors} | {a.journal or ''} | {a.year or ''} | {a.url}")
        parts.append("PUBMED EVIDENCE (metadata only):\n" + "\n".join(lines))
    return "\n\n".join(parts) if parts else "NO EVIDENCE RETRIEVED."


def get_chat_model() -> BaseChatModel | None:
    settings = get_settings()
    if not settings.llm_provider or not settings.llm_model:
        return None
    provider = settings.llm_provider.lower().strip()

    # OpenAI-compatible providers. "ollama" uses Ollama's local OpenAI-compatible API (free, no key).
    if provider in {"openai", "ollama", "openai_compatible"}:
        from langchain_openai import ChatOpenAI

        if provider == "ollama":
            base_url = settings.llm_base_url or "http://localhost:11434/v1"
            api_key = settings.openai_api_key or "ollama"
        else:
            base_url = settings.llm_base_url
            api_key = settings.openai_api_key
            if not api_key:
                return None

        kwargs = {
            "model": settings.llm_model,
            "temperature": settings.llm_temperature,
            "api_key": api_key,
        }
        if base_url:
            kwargs["base_url"] = base_url
        return ChatOpenAI(**kwargs)

    if provider in {"gemini", "google", "google_genai"}:
        if not settings.google_api_key:
            return None
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=settings.llm_model,
            temperature=settings.llm_temperature,
            google_api_key=settings.google_api_key,
        )

    return None


def _is_transient_llm_error(exc: Exception) -> bool:
    name = exc.__class__.__name__.lower()
    msg = str(exc).lower()
    if any(token in name for token in ("resourceexhausted", "unavailable", "ratelimit", "timeout")):
        return True
    return any(token in msg for token in ("429", "503", "rate limit", "high demand", "temporar"))


def _invoke_with_retry(model, messages: list[tuple[str, str]], *, attempts: int = 3) -> object:
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            return model.invoke(messages)
        except Exception as exc:  # noqa: BLE001 - provider SDKs vary
            last = exc
            if attempt == attempts - 1 or not _is_transient_llm_error(exc):
                raise
            time.sleep(1.5 * (attempt + 1))
    assert last is not None
    raise last


def synthesize_answer(*, question: str, chunks, pubmed_articles, disclaimer: str, history: list | None = None) -> tuple[ChatResponse, dict] | tuple[None, None]:
    """Return an LLM-synthesized evidence-grounded answer and token usage, or (None, None) if LLM unavailable."""
    model = get_chat_model()
    if model is None:
        return None, None

    citations: list[Citation] = []
    evidence_kinds: list[str] = []
    if chunks:
        evidence_kinds.append("framework")
        for chunk in chunks:
            citations.append(
                Citation(
                    kind="framework",
                    title=(chunk.metadata_json or {}).get("title") or "Owner Nutrition Framework",
                    source=chunk.source_id,
                    url=(chunk.metadata_json or {}).get("url"),
                    reference=(chunk.metadata_json or {}).get("reference")
                    or f"{chunk.source_id}#chunk-{chunk.chunk_index}",
                )
            )
    if pubmed_articles:
        evidence_kinds.append("pubmed")
        for article in pubmed_articles:
            author = article.authors[0] + " et al." if article.authors else "Unknown authors"
            details = ", ".join(part for part in [author, article.journal, article.year] if part)
            citations.append(
                Citation(
                    kind="pubmed",
                    title=article.title,
                    source="PubMed",
                    url=article.url,
                    reference=article.reference,
                    note=details or None,
                )
            )

    evidence = _format_evidence(chunks, pubmed_articles)
    history_text = ""
    if history:
        recent = []
        for m in history[-6:]:
            role = getattr(m, "role", "")
            content = getattr(m, "content", "")
            if role in {"user", "assistant"} and content:
                recent.append(f"{role.upper()}: {content[:500]}")
        if recent:
            history_text = "Recent conversation:\n" + "\n".join(recent) + "\n\n"

    messages = [
        ("system", SYSTEM_PROMPT),
        (
            "human",
            "{history}Question:\n{question}\n\nEvidence:\n{evidence}\n\n"
            "Write the answer. Cite evidence by reference labels like [PMID:...] or [google-doc:...#chunk-...]. "
            "If there is no evidence, say you don't have enough evidence.",
        ),
    ]
    # Avoid depending on init_chat_model; invoke with simple formatted messages.
    prompt = messages[1][1].format(history=history_text, question=question, evidence=evidence)
    result = _invoke_with_retry(model, [("system", messages[0][1]), ("human", prompt)])
    content = _extract_text(getattr(result, "content", result))

    # Extract token usage from response metadata (provider-specific)
    usage = {}
    if hasattr(result, "response_metadata"):
        meta = result.response_metadata
        # Common fields across providers
        usage["input_tokens"] = meta.get("token_usage", {}).get("prompt_tokens") or meta.get("prompt_tokens")
        usage["output_tokens"] = meta.get("token_usage", {}).get("completion_tokens") or meta.get("completion_tokens")
    elif hasattr(result, "usage_metadata"):
        # LangChain standard
        usage["input_tokens"] = result.usage_metadata.get("input_tokens")
        usage["output_tokens"] = result.usage_metadata.get("output_tokens")

    return (
        ChatResponse(answer=content.strip(), citations=citations, evidence_kinds=evidence_kinds, disclaimer=disclaimer),
        usage,
    )
