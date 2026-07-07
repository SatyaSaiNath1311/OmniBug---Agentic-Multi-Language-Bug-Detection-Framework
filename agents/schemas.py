"""
agents/schemas.py
─────────────────
Shared Pydantic schemas for Agent 1 (Bug Detector) and Agent 2 (Bug Describer).

Bug categories cover all supported languages:
  SmartRDI : identifier_error, api_misuse, argument_error, range_violation
  Universal : logic_error, type_error, null_reference, resource_leak,
              concurrency_error, syntax_error
"""

from __future__ import annotations

from typing import List, Literal
from pydantic import BaseModel, Field


# ── Agent 1 output ─────────────────────────────────────────────────────────────

class Bug(BaseModel):
    """A single detected bug in a code snippet (any language)."""

    line_number: int = Field(
        ...,
        description=(
            "1-indexed line number within the provided code snippet "
            "where the bug occurs."
        ),
    )
    line_content: str = Field(
        ...,
        description="The exact text of the buggy line (trimmed of leading whitespace is fine).",
    )
    bug_category: Literal[
        # ── Universal ───────────────────────────────────────────────────────
        "identifier_error",   # wrong fn/var/method/class name or typo
        "api_misuse",         # correct name but wrong usage, order, or pattern
        "argument_error",     # wrong arg type, count, unit, or order
        "logic_error",        # wrong condition, off-by-one, incorrect algorithm
        "type_error",         # type mismatch, unsafe cast, autoboxing pitfall
        "null_reference",     # null/None/undefined dereference without guard
        "resource_leak",      # file/connection/memory not properly released
        "concurrency_error",  # race condition, deadlock, missing sync
        "syntax_error",       # syntactically invalid code
        # ── SmartRDI / hardware-specific ────────────────────────────────────
        "range_violation",    # numeric value outside documented hardware limits
    ] = Field(
        ...,
        description=(
            "Category of the bug. Choose the most specific applicable category. "
            "Use 'range_violation' ONLY when the retrieved documentation context "
            "contains an explicit numeric limit to compare against."
        ),
    )


class BugDetectionResult(BaseModel):
    """Output schema for Agent 1 — Bug Detector."""

    bugs: List[Bug] = Field(
        ...,
        description=(
            "All bugs found in the snippet. May be empty if the code is correct, "
            "or contain multiple entries for samples with several distinct bugs."
        ),
    )


# ── Agent 2 output ─────────────────────────────────────────────────────────────

class BugExplanation(BaseModel):
    """A human-readable explanation for one (or a pair of causally linked) bugs."""

    line_number: int = Field(
        ...,
        description=(
            "Line number of the bug being explained. "
            "If two causally linked bugs are combined, use the earlier line number."
        ),
    )
    explanation: str = Field(
        ...,
        description=(
            "1-3 sentence explanation: what is wrong, why it is wrong "
            "(cite documentation or language rules where applicable), "
            "and the likely runtime consequence if clearly inferable."
        ),
    )


class BugDescriptionResult(BaseModel):
    """Output schema for Agent 2 — Bug Describer."""

    explanations: List[BugExplanation] = Field(
        ...,
        description=(
            "One entry per bug (or per causally-linked bug pair). "
            "Must have at least as many entries as there are distinct bugs, "
            "unless two bugs are combined."
        ),
    )
