"""
pipeline/orchestrator.py

Main orchestration loop for the OmniBug Detection System.

Flow for each row in samples.csv:
  1. Resolve the programming language (from 'Language' CSV column or auto-detect).
  2. Build a retrieval query from the row's Context + Explanation columns.
  3. Call the MCP server's `search_documents` tool to get documentation context.
  4. Agent 1 (Bug Detector) -> BugDetectionResult (possibly multiple bugs).
  5. Agent 2 (Bug Describer) -> BugDescriptionResult (one explanation per bug).
  6. Emit ONE output row PER detected bug into the output CSV.

Throttling: 2 API calls per sample, sleeping 5 seconds to stay within rate limits.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Optional

import pandas as pd

from agents.bug_detector import detect_bugs
from agents.bug_describer import describe_bugs
from agents.schemas import BugDetectionResult, BugDescriptionResult
from agents.lang_prompts import detect_language, normalise_language

logger = logging.getLogger(__name__)


# --- MCP Retrieval Helper ---

_mcp_warned: bool = False   # print the startup hint only once


async def _retrieve_from_mcp(query: str, mcp_url: str) -> str:
    """
    Call the MCP server's `search_documents` tool and return the top-5
    retrieved chunks as a single text block.

    Returns an empty string (with a console warning) if the server is not
    reachable — the pipeline continues without documentation context.
    """
    global _mcp_warned
    try:
        from fastmcp import Client  # type: ignore[import]

        async with Client(mcp_url) as client:
            result = await client.call_tool("search_documents", {"query": query})

        # `result` from fastmcp is typically a list of ContentBlock objects.
        # Our tool returns a JSON-encoded list of {"text": ..., "score": ...}.
        texts: list[str] = []
        items = result if isinstance(result, list) else [result]

        for item in items:
            # Extract the raw text payload (TextContent, str, or dict)
            raw: str = ""
            if hasattr(item, "text"):
                raw = item.text
            elif isinstance(item, dict):
                raw = item.get("text", "")
            else:
                raw = str(item)

            # The tool serialises its Python list as a JSON string
            try:
                docs = json.loads(raw)
                if isinstance(docs, list):
                    for doc in docs[:5]:
                        chunk = doc.get("text", "") if isinstance(doc, dict) else str(doc)
                        if chunk:
                            texts.append(chunk)
                elif raw:
                    texts.append(raw)
            except (json.JSONDecodeError, TypeError):
                if raw:
                    texts.append(raw)

        return "\n\n---\n\n".join(filter(None, texts))

    except (ConnectionRefusedError, OSError):
        if not _mcp_warned:
            _mcp_warned = True
            _print_mcp_warning(mcp_url)
        return ""

    except Exception as exc:
        if not _mcp_warned:
            _mcp_warned = True
            logger.warning(
                "⚠️  MCP server error (%s: %s).\n"
                "   Start it with:  python server/mcp_server.py",
                type(exc).__name__, exc,
            )
        return ""


def _print_mcp_warning(url: str) -> None:
    border = "═" * 62
    print(f"\n{border}")
    print("⚠️   MCP SERVER NOT REACHABLE")
    print(f"     URL: {url}")
    print()
    print("     The pipeline will continue WITHOUT documentation")
    print("     context.  Bug detection accuracy may be reduced,")
    print("     and range_violation bugs will not be flagged.")
    print()
    print("     To enable full retrieval-augmented analysis:")
    print("       1.  Index your docs (if not done yet):")
    print("             python scripts/index_docs.py")
    print("       2.  Start the MCP server in a separate terminal:")
    print("             python server/mcp_server.py")
    print("       3.  Re-run:  python main.py")
    print(f"{border}\n")


# --- Pipeline Execution ---

async def run_pipeline(
    samples_path: str,
    output_path: str,
    api_key: str,
    mcp_url: str = "http://localhost:8003/sse",
    detector_model: str = "llama-3.1-8b-instant",   # high daily limit; 70b is fallback
    describer_model: str = "llama-3.1-8b-instant",  # high daily limit; 70b is fallback
) -> pd.DataFrame:
    """
    Process all rows in samples_path and write bug_report.csv to output_path.

    Args:
        api_key: Gemini API key (used by both agents).
    Returns:
        DataFrame of output rows (one row per detected bug).
    """
    # Load dataset
    df = pd.read_csv(samples_path)
    total = len(df)
    logger.info("Loaded %d samples from %s", total, samples_path)

    output_rows: list[dict] = []

    # Per-sample loop
    for position, (_, row) in enumerate(df.iterrows(), start=1):
        code_id          = row["ID"]
        incorrect_code   = str(row["Code"])
        context_hint     = str(row.get("Context", "")).strip()
        explanation_hint = str(row.get("Explanation", "")).strip()

        # Resolve programming language
        if "Language" in df.columns and str(row.get("Language", "")).strip():
            raw_lang = str(row["Language"]).strip()
            language = normalise_language(raw_lang)
        else:
            language = detect_language(incorrect_code)

        _print_progress(position, total, code_id, language)

        # Build retrieval query
        retrieval_query = " ".join(filter(None, [context_hint, explanation_hint]))
        if not retrieval_query:
            # Fallback: use first 300 chars of the code as a semantic hint
            retrieval_query = incorrect_code[:300]

        # Step 1: Retrieve documentation context from MCP
        retrieved_context = await _retrieve_from_mcp(retrieval_query, mcp_url)
        ctx_status = f"{len(retrieved_context)} chars" if retrieved_context else "NONE (MCP offline)"
        print(f"     📡 Retrieved context: {ctx_status}")

        # Step 2: Agent 1 - Bug Detector (Groq)
        try:
            detection_result: BugDetectionResult = detect_bugs(
                code=incorrect_code,
                retrieved_context=retrieved_context,
                api_key=api_key,
                language=language,
                model_name=detector_model,
            )
        except Exception as exc:
            logger.error("  ❌  Bug Detector failed for ID %s: %s", code_id, exc)
            detection_result = BugDetectionResult(bugs=[])

        n_bugs = len(detection_result.bugs)
        if n_bugs == 0:
            logger.warning("  ⚠️   No bugs detected for Code ID %s", code_id)
        else:
            print(f"     🐛 Detected {n_bugs} bug(s):")
            for b in detection_result.bugs:
                preview = b.line_content.strip()[:55]
                print(f"        Line {b.line_number:>3} [{b.bug_category}] {preview!r}")

        # Step 3: Agent 2 - Bug Describer (Groq)
        try:
            description_result: BugDescriptionResult = describe_bugs(
                code=incorrect_code,
                detection_result=detection_result,
                retrieved_context=retrieved_context,
                api_key=api_key,
                language=language,
                model_name=describer_model,
            )
        except Exception as exc:
            logger.error("  ❌  Bug Describer failed for ID %s: %s", code_id, exc)
            description_result = BugDescriptionResult(explanations=[])

        # Build line_number → explanation lookup
        explanation_map: dict[int, str] = {
            e.line_number: e.explanation
            for e in description_result.explanations
        }

        # Step 4: Emit one output row per bug
        for bug in detection_result.bugs:
            explanation = explanation_map.get(
                bug.line_number,
                f"Bug detected at line {bug.line_number} ({bug.bug_category}); "
                "explanation generation failed.",
            )
            output_rows.append(
                {
                    "Code ID":              code_id,
                    "Language":             language,
                    "Detected Bug Line":    bug.line_number,
                    "Bug Category":         bug.bug_category,
                    "Generated Explanation": explanation,
                }
            )
        
        # Throttle: 2 API calls per sample; sleep 5s to stay within 30 RPM
        time.sleep(5)

    # Write output CSV
    output_df = pd.DataFrame(
        output_rows,
        columns=["Code ID", "Language", "Detected Bug Line", "Bug Category", "Generated Explanation"],
    )
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    output_df.to_csv(output_path, index=False)

    # Print run summary
    _print_summary(total, output_df, output_path)

    return output_df


# --- Console Print Helpers ---

def _print_progress(pos: int, total: int, code_id, language: str = "") -> None:
    pct = int(pos / total * 100)
    bar_filled = pct // 5
    bar = "█" * bar_filled + "░" * (20 - bar_filled)
    lang_tag = f"  [{language}]" if language else ""
    print(f"\n[{pos:>2}/{total}] {bar} {pct:>3}%  Code ID: {code_id}{lang_tag}")


def _print_summary(
    total_samples: int,
    df: pd.DataFrame,
    output_path: str,
) -> None:
    border = "═" * 62
    print(f"\n{border}")
    print("📊  BUG DETECTION SUMMARY")
    print(border)
    print(f"  Samples processed  : {total_samples}")
    print(f"  Total bugs found   : {len(df)}")

    if not df.empty:
        print("\n  Bugs by category:")
        counts = df["Bug Category"].value_counts()
        
        # Dynamically list all categories found in the current run
        all_cats = df["Bug Category"].unique().tolist()
        # Sort alphabetically for a stable layout
        all_cats.sort()
        
        max_count = counts.max() if len(counts) else 1
        for cat in all_cats:
            n = counts.get(cat, 0)
            bar = "█" * int(n / max_count * 20)
            print(f"    {cat:<22} {n:>3}  {bar}")

        print(f"\n  Samples with 0 bugs detected : "
              f"{total_samples - df['Code ID'].nunique()}")
        print(f"  Samples with 2+ bugs         : "
              f"{(df.groupby('Code ID').size() > 1).sum()}")

    print(f"\n  ✅  Output saved to: {output_path}")
    print(border + "\n")
