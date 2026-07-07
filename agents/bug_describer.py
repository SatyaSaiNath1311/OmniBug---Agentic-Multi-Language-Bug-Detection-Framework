"""
agents/bug_describer.py
───────────────────────
Agent 2 — Bug Describer

Uses Groq with multi-model fallback:
  Primary  : llama-3.3-70b-versatile  (best reasoning for bug explanations)
  Fallback : llama-3.1-8b-instant     (separate quota pool)

Supports any programming language via lang_prompts.py.
Context trimmed to 2,000 chars to leave room for bugs list.
temperature=0.1 for consistent, precise explanations.

Produces 1-3 sentence explanations per detected bug.
Causally-linked bugs are merged into one explanation.
Every detected line always gets an explanation (gap-fill logic).
"""

from __future__ import annotations

import json
import logging
import time

from openai import OpenAI, RateLimitError

from agents.schemas import BugDetectionResult, BugDescriptionResult, BugExplanation
from agents.lang_prompts import get_describer_prompt, normalise_language

logger = logging.getLogger(__name__)

_GROQ_BASE_URL    = "https://api.groq.com/openai/v1"
_PRIMARY_MODEL    = "llama-3.1-8b-instant"   # high daily limit on free tier
_FALLBACK_MODEL   = "llama-3.3-70b-versatile" # accurate but lower daily quota
_MAX_CONTEXT_CHARS = 2000   # leave room for bugs list + code snippet

_SCHEMA_HINT = """\
Return a JSON object EXACTLY matching this schema:
{
  "explanations": [
    {
      "line_number": <int>,
      "explanation": "<1-3 sentence explanation>"
    }
  ]
}\
"""


def describe_bugs(
    code: str,
    detection_result: BugDetectionResult,
    retrieved_context: str,
    api_key: str,
    language: str = "auto",
    model_name: str = _PRIMARY_MODEL,
    max_retries: int = 6,
) -> BugDescriptionResult:
    """
    Agent 2: Generate explanations for every detected bug via Groq.

    Args:
        code: The code snippet that was analysed.
        detection_result: Output from Agent 1 (Bug Detector).
        retrieved_context: Documentation context from MCP server.
        api_key: Groq API key.
        language: Programming language ('python', 'java', 'smartrdi', 'auto', etc.)
        model_name: Primary Groq model. Falls back to llama-3.1-8b-instant.
        max_retries: Max retry attempts per model before trying fallback.

    Returns:
        BugDescriptionResult with one explanation per bug (or merged group).
    """
    if not detection_result.bugs:
        return BugDescriptionResult(explanations=[])

    resolved_lang = normalise_language(language)
    system_prompt = get_describer_prompt(resolved_lang)

    client = OpenAI(
        api_key=api_key,
        base_url=_GROQ_BASE_URL,
        default_headers={"HTTP-Referer": "https://github.com/smartrdi-bug-detector"},
    )

    context_block = _trim_context(retrieved_context, _MAX_CONTEXT_CHARS)
    user_message  = _build_user_message(code, detection_result, context_block)
    model_cascade = _build_model_cascade(model_name)

    for model in model_cascade:
        result = _call_with_retries(
            client, model, system_prompt, user_message, detection_result, max_retries
        )
        if result is not None:
            return result

    logger.error("Bug Describer: all models exhausted — using fallback explanations.")
    return _fallback(detection_result)


# --- Internal Helpers ---

def _build_model_cascade(primary: str) -> list[str]:
    cascade = [primary]
    if _FALLBACK_MODEL != primary:
        cascade.append(_FALLBACK_MODEL)
    return cascade


def _trim_context(context: str, max_chars: int) -> str:
    if not context or not context.strip():
        return "No documentation context available."
    trimmed = context.strip()[:max_chars]
    if len(context.strip()) > max_chars:
        trimmed += "\n[… context truncated …]"
    return trimmed


def _build_user_message(
    code: str,
    detection_result: BugDetectionResult,
    context_block: str,
) -> str:
    bugs_block = "\n".join(
        f"  Line {b.line_number} [{b.bug_category}]: {b.line_content.strip()}"
        for b in detection_result.bugs
    )
    return f"""\
RETRIEVED DOCUMENTATION CONTEXT:
────────────────────────────────────────────────────────────────────────────────
{context_block}
────────────────────────────────────────────────────────────────────────────────

CODE SNIPPET (1-indexed lines):
────────────────────────────────────────────────────────────────────────────────
{_number_lines(code)}
────────────────────────────────────────────────────────────────────────────────

DETECTED BUGS TO EXPLAIN:
{bugs_block}

Task: Write one 1-3 sentence explanation per bug. Merge causally-linked bugs.

{_SCHEMA_HINT}
"""


def _call_with_retries(
    client: OpenAI,
    model: str,
    system_prompt: str,
    user_message: str,
    detection_result: BugDetectionResult,
    max_retries: int,
) -> BugDescriptionResult | None:
    """Call Groq with the given model. Returns None if all retries fail."""
    for attempt in range(1, max_retries + 1):
        try:
            response = client.chat.completions.create(
                model=model,
                response_format={"type": "json_object"},
                temperature=0.1,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user",   "content": user_message},
                ],
            )
            raw = response.choices[0].message.content.strip()
            raw = _strip_markdown(raw)
            logger.debug("Bug Describer [%s] raw: %s", model, raw)
            data = json.loads(raw)
            parsed = BugDescriptionResult(**data)
            return _fill_missing(parsed, detection_result)

        except RateLimitError:
            wait = min(2 ** attempt, 60)
            logger.warning(
                "Bug Describer [%s] rate-limited (attempt %d/%d). Retrying in %ds…",
                model, attempt, max_retries, wait,
            )
            time.sleep(wait)
        except json.JSONDecodeError as exc:
            logger.error("Bug Describer [%s] JSON parse error: %s", model, exc)
            return _fallback(detection_result)
        except Exception as exc:
            logger.error("Bug Describer [%s] error: %s", model, exc)
            if attempt < max_retries:
                time.sleep(min(2 ** attempt, 30))
            else:
                return None  # try next model in cascade

    return None


# ── Fill-missing / fallback ────────────────────────────────────────────────────

def _fill_missing(
    result: BugDescriptionResult,
    detection: BugDetectionResult,
) -> BugDescriptionResult:
    """Ensure every detected bug line has an explanation (handle merged groups)."""
    explained = {e.line_number for e in result.explanations}
    for bug in detection.bugs:
        if bug.line_number not in explained:
            earlier = [e.line_number for e in result.explanations
                       if e.line_number < bug.line_number]
            if earlier:
                note = f"Causally linked to line {max(earlier)} (see explanation above)."
            else:
                note = (f"[{bug.bug_category}] {bug.line_content.strip()} — "
                        "see adjacent bug explanation.")
            result.explanations.append(
                BugExplanation(line_number=bug.line_number, explanation=note)
            )
    result.explanations.sort(key=lambda e: e.line_number)
    return result


def _fallback(detection: BugDetectionResult) -> BugDescriptionResult:
    return BugDescriptionResult(
        explanations=[
            BugExplanation(
                line_number=b.line_number,
                explanation=f"[{b.bug_category}] {b.line_content.strip()} — API error.",
            )
            for b in detection.bugs
        ]
    )


# ── Utilities ──────────────────────────────────────────────────────────────────

def _number_lines(code: str) -> str:
    lines = code.splitlines()
    width = len(str(len(lines)))
    return "\n".join(f"{str(i+1).rjust(width)} | {l}" for i, l in enumerate(lines))


def _strip_markdown(text: str) -> str:
    if text.startswith("```"):
        lines = text.splitlines()
        return "\n".join(l for l in lines if not l.startswith("```")).strip()
    return text
