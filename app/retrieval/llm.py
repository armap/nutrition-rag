from __future__ import annotations

import re
import time

from langchain_core.language_models.chat_models import BaseChatModel

from app.api.schemas import ChatResponse, Citation
from app.core.config import get_settings
from app.observability.langsmith import langsmith_run_config


SYSTEM_PROMPT = """You are a nutrition research assistant.
Answer using ONLY the evidence provided.

Rules:
- Do not fabricate references, studies, facts, or citations.
- Separate claims by evidence type: Owner framework, PubMed/external research, Expert/social (if provided).
- If evidence is missing or incomplete, say so clearly.
- If evidence conflicts, explain the conflict.
- Do not give medical advice. Include a brief non-medical-advice note in plain language.
- Prefer clear, practical, complete explanations grounded in the cited evidence."""

PUBLIC_CHAT_SYSTEM_PROMPT = """You are a nutrition research assistant answering inside a simple plain-text chat widget.
Answer using ONLY the evidence provided, with the OWNER FRAMEWORK EVIDENCE as the primary source.

Rules:
- Use ALL relevant information from the provided OWNER FRAMEWORK EVIDENCE that directly answers the question. Do not stop early, do not skim, and do not omit relevant sections of the document.
- Write a complete, detailed, comprehensive answer in natural human-readable plain prose. Multiple paragraphs are allowed and encouraged whenever the framework covers several relevant points; cover every directly relevant point from the document.
- Write the answer in the requested response language when one is specified; otherwise write it in the same language as the question.
- Never refuse to answer or claim that the evidence is insufficient when the framework contains related guidance, including general diet questions such as the best diet to lose weight or avoid overweight. If a specific detail genuinely is not in the framework, simply leave that detail out instead of inventing it; do not add a refusal or disclaimer.
- Treat PUBMED EVIDENCE (metadata only) as supplementary context; it must not displace, override, or shorten the framework guidance, and metadata-only results are never a reason to refuse.
- Use NO markdown or formatting: no bold, italics, underscores, hashes/headings, backticks, bullet points, numbered lists, or tables.
- Use NO links, URLs, Google Doc links, or bracket citation markers (such as [PMID:...] or [google-doc:...#chunk-...]).
- Do NOT include a References, Cites, Fonts, or Sources section, and do NOT add a disclaimer or medical-advice note.
- Do NOT start with "Based on the provided evidence" or similar preambles; answer directly.
- Do not fabricate references, studies, facts, or citations; use only the provided framework evidence (and PubMed metadata if provided).
- If evidence conflicts, say so plainly in prose."""

# Plain-text chat uses the comprehensive public prompt.
PLAIN_SYSTEM_PROMPT = PUBLIC_CHAT_SYSTEM_PROMPT


_URL_RE = re.compile(
    r"(?:https?://|www\.)\S+|\b(?:docs\.google\.com|pubmed\.ncbi\.nlm\.nih\.gov|doi\.org)/\S+",
    re.IGNORECASE,
)
_MARKDOWN_LINK_RE = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_BRACKET_MARKER_RE = re.compile(r"\[[^\]]*\]")
_CITATION_MARKER_RE = re.compile(
    r"\b(?:pmid\s*[:#-]?\s*\d+|doi\s*[:#]\s*\S+|google-doc:[^\s,.;)]+|chunk-\d+)\b",
    re.IGNORECASE,
)
# Line-based patterns use [ \t] rather than \s so they never consume blank-line
# paragraph breaks while stripping markdown.
_HEADING_RE = re.compile(r"^[ \t]*#{1,6}[ \t]*", re.MULTILINE)
_LIST_MARKER_RE = re.compile(r"^[ \t]*(?:[-*+•]|\d+[.)])[ \t]+", re.MULTILINE)
_TABLE_SEPARATOR_RE = re.compile(r"^[ \t]*\|?[ \t]*:?-{2,}[ \t:|-]*\|?[ \t]*$", re.MULTILINE)
_BLOCKQUOTE_RE = re.compile(r"^[ \t]*>[ \t]?", re.MULTILINE)
_SECTION_RE = re.compile(
    r"(?:^|\n)[ \t]*(?:#{1,6}[ \t]*)?"
    r"(?:references?|citations?|cites?|fonts?|sources?|bibliography)[ \t]*(?::|[ \t]*$)",
    re.IGNORECASE,
)
_PREAMBLE_RE = re.compile(
    r"\b(?:based on|according to|using)\s+(?:the\s+)?"
    r"(?:provided|retrieved|available|given|current|supplied)\s+evidence\s*[,:]?\s*",
    re.IGNORECASE,
)
_DISCLAIMER_RE = re.compile(
    r"(not medical advice|not (?:intended as|constitute|be considered|provide) medical advice|"
    r"informational purposes only|not a substitute for (?:medical|professional)|"
    r"consult (?:a |your |with )?(?:qualified |healthcare |health |medical |registered )?"
    r"(?:health professional|healthcare provider|medical professional|doctor|physician|dietitian|professional)|"
    r"seek (?:medical|professional|qualified) advice|"
    r"for personal(?:ized)? (?:medical |nutrition |health )?guidance|"
    r"limited to retrieved evidence|may be incomplete|"
    r"if evidence conflicts|not (?:intended to )?diagnose|"
    r"always (?:talk to|check with|consult))",
    re.IGNORECASE,
)


def sanitize_plain_text(text: str) -> str:
    """Strip markdown, links, citations, headings, and disclaimers from LLM prose.

    Defensive second layer behind PLAIN_SYSTEM_PROMPT for the plain-text widget.
    """
    if not text:
        return ""

    cleaned = _MARKDOWN_LINK_RE.sub(r"\1", text)
    cleaned = _URL_RE.sub("", cleaned)
    cleaned = _BRACKET_MARKER_RE.sub("", cleaned)
    cleaned = _CITATION_MARKER_RE.sub("", cleaned)
    cleaned = _SECTION_RE.split(cleaned, maxsplit=1)[0]
    cleaned = re.sub(r"```[a-zA-Z0-9]*", "", cleaned)
    cleaned = _TABLE_SEPARATOR_RE.sub("", cleaned)
    cleaned = _HEADING_RE.sub("", cleaned)
    cleaned = _LIST_MARKER_RE.sub("", cleaned)
    cleaned = _BLOCKQUOTE_RE.sub("", cleaned)
    cleaned = cleaned.replace("|", " ")
    for token in ("**", "__", "`", "*", "_", "#"):
        cleaned = cleaned.replace(token, "")

    # Preserve multi-paragraph prose: collapse soft line wraps within a paragraph,
    # keep blank-line paragraph breaks, and filter disclaimers sentence by sentence.
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = "\n".join(" ".join(line.split()) for line in cleaned.split("\n"))
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    paragraphs: list[str] = []
    for paragraph in re.split(r"\n{2,}", cleaned):
        paragraph = re.sub(r"[ \t]*\n[ \t]*", " ", paragraph).strip()
        paragraph = _PREAMBLE_RE.sub("", paragraph).strip()
        sentences = [
            sentence.strip()
            for sentence in re.split(r"(?<=[.!?])\s+", paragraph)
            if sentence.strip() and not _DISCLAIMER_RE.search(sentence)
        ]
        text = " ".join(sentences).strip()
        if text:
            paragraphs.append(text)
    return "\n\n".join(paragraphs)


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


def _invoke_with_retry(
    model,
    messages: list[tuple[str, str]],
    *,
    attempts: int = 3,
    config: dict | None = None,
) -> object:
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            if config:
                return model.invoke(messages, config=config)
            return model.invoke(messages)
        except Exception as exc:  # noqa: BLE001 - provider SDKs vary
            last = exc
            if attempt == attempts - 1 or not _is_transient_llm_error(exc):
                raise
            time.sleep(1.5 * (attempt + 1))
    assert last is not None
    raise last


def synthesize_answer(
    *,
    question: str,
    chunks,
    pubmed_articles,
    disclaimer: str,
    history: list | None = None,
    plain: bool = False,
    response_language: str | None = None,
    trace_metadata: dict | None = None,
) -> tuple[ChatResponse, dict] | tuple[None, None]:
    """Return an LLM-synthesized evidence-grounded answer and token usage, or (None, None) if LLM unavailable.

    When ``plain=True`` the prompt asks for plain prose without formatting, links,
    citations, or disclaimers, and the resulting answer is sanitized defensively.
    """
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

    system_prompt = PLAIN_SYSTEM_PROMPT if plain else SYSTEM_PROMPT
    language_names = {"ca": "Catalan", "es": "Spanish", "en": "English"}
    requested_language = language_names.get((response_language or "").lower())
    language_instruction = (
        f" Write the full answer in {requested_language}."
        if plain and requested_language
        else ""
    )
    no_evidence_instruction = " If there is no evidence, say you don't have enough evidence."
    human_template = (
        "{history}Question:\n{question}\n\nEvidence:\n{evidence}\n\n"
        + (
            "Write a complete, comprehensive plain-prose answer using ALL relevant "
            "OWNER FRAMEWORK EVIDENCE that directly answers the question; cover every "
            "directly relevant point, in multiple paragraphs if needed. Do not include "
            "markdown, links, citation markers, headings, lists, disclaimers, or a preamble. "
            "Never refuse to answer when the framework contains related guidance."
            + language_instruction
            if plain
            else "Write the answer. Cite evidence by reference labels like [PMID:...] or [google-doc:...#chunk-...]."
        )
        + (no_evidence_instruction if not (chunks or pubmed_articles) else "")
    )
    # Avoid depending on init_chat_model; invoke with simple formatted messages.
    prompt = human_template.format(history=history_text, question=question, evidence=evidence)
    run_config = langsmith_run_config(
        trace_metadata,
        run_name="public.chat.synthesize" if plain else "chat.synthesize",
    )
    result = _invoke_with_retry(
        model,
        [("system", system_prompt), ("human", prompt)],
        config=run_config if trace_metadata else None,
    )
    content = _extract_text(getattr(result, "content", result))
    if plain:
        content = sanitize_plain_text(content)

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
        ChatResponse(
            answer=content.strip(),
            citations=citations,
            evidence_kinds=evidence_kinds,
            disclaimer="" if plain else disclaimer,
        ),
        usage,
    )
