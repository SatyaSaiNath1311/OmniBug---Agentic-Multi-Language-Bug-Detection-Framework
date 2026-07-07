"""
agents/bug_detector.py
──────────────────────
Agent 1 — Bug Detector

Uses Groq with multi-model fallback:
  Primary  : llama-3.3-70b-versatile  (best accuracy, 12K TPM / 30 RPM)
  Fallback : llama-3.1-8b-instant     (separate quota pool, 20K TPM / 30 RPM)

Supports any programming language via lang_prompts.py.
Context trimmed to 3,000 chars to stay within TPM limits.
temperature=0.0 for deterministic, consistent bug identification.
"""

from __future__ import annotations

import json
import logging
import time

from openai import OpenAI, RateLimitError

from agents.schemas import BugDetectionResult
from agents.lang_prompts import get_detector_prompt, detect_language, normalise_language

logger = logging.getLogger(__name__)

_GROQ_BASE_URL    = "https://api.groq.com/openai/v1"
_PRIMARY_MODEL    = "llama-3.1-8b-instant"   # high daily limit on free tier
_FALLBACK_MODEL   = "llama-3.3-70b-versatile" # accurate but lower daily quota
_MAX_CONTEXT_CHARS = 3000   # keep total prompt well under 12K tokens

_SCHEMA_HINT = """\
Return a JSON object EXACTLY matching this schema (no extra keys):
{
  "bugs": [
    {
      "line_number": <int, 1-indexed>,
      "line_content": "<exact text of the buggy line>",
      "bug_category": "<one of: identifier_error | api_misuse | argument_error | \
logic_error | type_error | null_reference | resource_leak | concurrency_error | \
syntax_error | range_violation>"
    }
  ]
}
If the code has NO bugs, return: {"bugs": []}\
"""


def detect_bugs(
    code: str,
    retrieved_context: str,
    api_key: str,
    language: str = "auto",
    model_name: str = _PRIMARY_MODEL,
    max_retries: int = 6,
) -> BugDetectionResult:
    """
    Agent 1: Detect all bugs in a code snippet via Groq.

    Args:
        code: The code snippet to analyse.
        retrieved_context: Documentation context from MCP server (may be empty).
        api_key: Groq API key.
        language: Programming language ('python', 'java', 'smartrdi', 'auto', etc.)
                  'auto' triggers automatic detection from the code content.
        model_name: Primary Groq model. Falls back to llama-3.1-8b-instant.
        max_retries: Max retry attempts per model before trying fallback.

    Returns:
        BugDetectionResult with all detected bugs.
    """
    # Resolve language
    resolved_lang = _resolve_language(language, code)
    system_prompt = get_detector_prompt(resolved_lang)
    logger.info("Bug Detector: language=%s (requested=%s)", resolved_lang, language)

    client = OpenAI(
        api_key=api_key,
        base_url=_GROQ_BASE_URL,
        default_headers={"HTTP-Referer": "https://github.com/smartrdi-bug-detector"},
    )

    context_block = _trim_context(retrieved_context, _MAX_CONTEXT_CHARS)
    user_message  = _build_user_message(code, context_block)
    model_cascade = _build_model_cascade(model_name)

    for model in model_cascade:
        result = _call_with_retries(client, model, system_prompt, user_message, max_retries)
        if result is not None:
            return result

    logger.error("Bug Detector: all models exhausted — returning empty result.")
    return BugDetectionResult(bugs=[])


# --- Internal Helpers ---

def _resolve_language(language: str, code: str) -> str:
    """Normalise and optionally auto-detect the language."""
    normed = normalise_language(language)
    if normed in ("auto", ""):
        detected = detect_language(code)
        logger.debug("Auto-detected language: %s", detected)
        return detected
    return normed


def _build_model_cascade(primary: str) -> list[str]:
    """Return [primary, fallback] deduplicated."""
    cascade = [primary]
    if _FALLBACK_MODEL != primary:
        cascade.append(_FALLBACK_MODEL)
    return cascade


def _trim_context(context: str, max_chars: int) -> str:
    if not context or not context.strip():
        return "No documentation context — do NOT flag range_violation."
    trimmed = context.strip()[:max_chars]
    if len(context.strip()) > max_chars:
        trimmed += "\n[… context truncated to fit token limits …]"
    return trimmed


def _build_user_message(code: str, context_block: str) -> str:
    return f"""\
RETRIEVED DOCUMENTATION CONTEXT:
────────────────────────────────────────────────────────────────────────────────
{context_block}
────────────────────────────────────────────────────────────────────────────────

CODE SNIPPET (lines are 1-indexed):
────────────────────────────────────────────────────────────────────────────────
{_number_lines(code)}
────────────────────────────────────────────────────────────────────────────────

Task: Identify ALL bugs in the snippet above.

{_SCHEMA_HINT}
"""


def _call_with_retries(
    client: OpenAI,
    model: str,
    system_prompt: str,
    user_message: str,
    max_retries: int,
) -> BugDetectionResult | None:
    """Call Groq with the given model. Returns None if all retries fail."""
    for attempt in range(1, max_retries + 1):
        try:
            response = client.chat.completions.create(
                model=model,
                response_format={"type": "json_object"},
                temperature=0.0,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user",   "content": user_message},
                ],
            )
            raw = response.choices[0].message.content.strip()
            raw = _strip_markdown(raw)
            logger.debug("Bug Detector [%s] raw: %s", model, raw)
            data = json.loads(raw)
            return BugDetectionResult(**data)

        except RateLimitError:
            wait = min(2 ** attempt, 60)
            logger.warning(
                "Bug Detector [%s] rate-limited (attempt %d/%d). Retrying in %ds…",
                model, attempt, max_retries, wait,
            )
            time.sleep(wait)
        except json.JSONDecodeError as exc:
            logger.error("Bug Detector [%s] JSON parse error: %s", model, exc)
            return BugDetectionResult(bugs=[])
        except Exception as exc:
            logger.error("Bug Detector [%s] error: %s", model, exc)
            if attempt < max_retries:
                time.sleep(min(2 ** attempt, 30))
            else:
                return None  # signal to try the next model in cascade

    return None  # all retries exhausted for this model


def _number_lines(code: str) -> str:
    lines = code.splitlines()
    width = len(str(len(lines)))
    return "\n".join(f"{str(i+1).rjust(width)} | {l}" for i, l in enumerate(lines))


def _strip_markdown(text: str) -> str:
    """Remove ```json ... ``` fences that some models add."""
    if text.startswith("```"):
        lines = text.splitlines()
        lines = [l for l in lines if not l.startswith("```")]
        return "\n".join(lines).strip()
    return text
