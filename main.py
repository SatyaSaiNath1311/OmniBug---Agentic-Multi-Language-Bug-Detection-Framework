"""
main.py
───────
Entry point for the Multi-Language Agentic Bug Detection System.

Usage:
    python main.py
    python main.py --samples samples.csv              # SmartRDI (auto-detected)
    python main.py --samples samples_multilang.csv    # Python/Java/JS/SmartRDI mix
    python main.py --output output/bug_report.csv
    python main.py --help

Prerequisites:
    1.  pip install -r requirements.txt
    2.  Create .env with GROQ_API_KEY=<your key>
    3.  python scripts/index_docs.py        (index SmartRDI docs, optional)
    4.  python server/mcp_server.py         (in a separate terminal, optional)
    5.  python main.py                      (this file)
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path


# ── Logging setup ──────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s | %(name)s | %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger(__name__)


# ── Helpers ────────────────────────────────────────────────────────────────────

def _load_api_key() -> str:
    """Load GROQ_API_KEY from .env. Exits with a clear message if missing."""
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass

    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key:
        print(
            "\n❌  GROQ_API_KEY is not set.\n"
            "    Add it to your .env file:\n\n"
            "        GROQ_API_KEY=gsk_xxxx\n\n"
            "    Get a free key at: https://console.groq.com/keys\n"
        )
        sys.exit(1)
    return key


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="SmartRDI Agentic Bug Detection System",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument(
        "--samples", default="samples.csv",
        help="Path to the input CSV (ID, Explanation, Context, Code, Correct Code).",
    )
    p.add_argument(
        "--output", default="output/bug_report.csv",
        help="Path for the generated bug report CSV.",
    )
    p.add_argument(
        "--mcp-url", default="http://localhost:8003/sse",
        help="SSE URL of the FastMCP documentation server.",
    )
    p.add_argument(
        "--detector-model", default="llama-3.1-8b-instant",
        help="Primary Groq model for Agent 1 (Bug Detector). Falls back to llama-3.3-70b-versatile.",
    )
    p.add_argument(
        "--describer-model", default="llama-3.1-8b-instant",
        help="Primary Groq model for Agent 2 (Bug Describer). Falls back to llama-3.3-70b-versatile.",
    )
    return p.parse_args()


# ── Main ───────────────────────────────────────────────────────────────────────

async def _main() -> None:
    args = _parse_args()

    # ── Banner ─────────────────────────────────────────────────────────────────
    border = "═" * 62
    print(f"\n{border}")
    print("🤖  Multi-Language Agentic Bug Detection System")
    print(border)
    print(f"  Samples  : {args.samples}")
    print(f"  Output   : {args.output}")
    print(f"  Agent 1  : Bug Detector  → Groq ({args.detector_model}) [primary]")
    print(f"             Fallback      → Groq (llama-3.3-70b-versatile) [if quota exhausted]")
    print(f"  Agent 2  : Bug Describer → Groq ({args.describer_model}) [primary]")
    print(f"             Fallback      → Groq (llama-3.3-70b-versatile) [if quota exhausted]")
    print(f"  Languages: auto-detected per row (or from 'Language' CSV column)")
    print(f"  MCP URL  : {args.mcp_url}")
    print(f"{border}\n")

    # ── Validate inputs ────────────────────────────────────────────────────────
    if not Path(args.samples).exists():
        logger.error("❌  Samples file not found: %s", args.samples)
        sys.exit(1)

    # ── API key ────────────────────────────────────────────────────────────────
    api_key = _load_api_key()
    logger.info("✅  GROQ_API_KEY loaded: %s...", api_key[:10])

    # ── Run pipeline ───────────────────────────────────────────────────────────
    from pipeline.orchestrator import run_pipeline  # late import keeps startup fast

    await run_pipeline(
        samples_path=args.samples,
        output_path=args.output,
        api_key=api_key,
        mcp_url=args.mcp_url,
        detector_model=args.detector_model,
        describer_model=args.describer_model,
    )


if __name__ == "__main__":
    asyncio.run(_main())
