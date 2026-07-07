"""
scripts/index_docs.py
─────────────────────
One-time script to index SmartRDI documentation files into the llama-index
vector store so the MCP server can retrieve them.

Place PDF / HTML / Markdown / TXT files in ./docs/ then run:

    python scripts/index_docs.py

Options:
    --docs-dir     Directory containing SmartRDI doc files  (default: ./docs)
    --storage-dir  Where to persist the vector index        (default: ./server/storage)
    --model-dir    Path to the HuggingFace embedding model  (default: ./server/embedding_model)
    --top-k        Number of chunks to retrieve per query   (default: 20)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


SUPPORTED_EXTENSIONS = {".pdf", ".html", ".htm", ".md", ".txt"}


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Index SmartRDI documentation into the llama-index vector store."
    )
    p.add_argument("--docs-dir",     default="./docs",                  help="Directory of doc files")
    p.add_argument("--storage-dir",  default="./server/storage",        help="Vector store output directory")
    p.add_argument("--model-dir",    default="./server/embedding_model", help="HuggingFace embedding model path")
    p.add_argument("--top-k",        default=20, type=int,              help="Retrieval top-k (stored in retriever config)")
    return p.parse_args()


def main() -> None:
    args = parse_args()

    docs_dir    = Path(args.docs_dir).resolve()
    storage_dir = Path(args.storage_dir).resolve()
    model_dir   = Path(args.model_dir).resolve()

    # ── Validate inputs ───────────────────────────────────────────────────────
    if not docs_dir.exists():
        print(f"❌  docs directory not found: {docs_dir}")
        print("    Create it and drop your SmartRDI doc files inside.")
        sys.exit(1)

    doc_files = [
        f for f in docs_dir.rglob("*")
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
    ]
    if not doc_files:
        print(f"❌  No supported doc files found in {docs_dir}")
        print(f"    Supported formats: {', '.join(sorted(SUPPORTED_EXTENSIONS))}")
        sys.exit(1)

    print(f"📚  Found {len(doc_files)} file(s) in {docs_dir}:")
    for f in doc_files:
        print(f"      {f.relative_to(docs_dir)}")

    if not model_dir.exists():
        print(f"\n❌  Embedding model not found at {model_dir}")
        print("    Ensure the BAAI/bge-base-en-v1.5 model is downloaded there.")
        sys.exit(1)

    # ── Load llama-index components ───────────────────────────────────────────
    print("\n🔧  Loading embedding model …")
    from llama_index.embeddings.huggingface import HuggingFaceEmbedding
    from llama_index.core import (
        SimpleDirectoryReader,
        VectorStoreIndex,
        Settings,
    )

    embed_model = HuggingFaceEmbedding(model_name=str(model_dir))
    Settings.embed_model = embed_model
    print(f"    ✅  Embedding model loaded from {model_dir}")

    # ── Load documents ────────────────────────────────────────────────────────
    print("\n📖  Loading documents …")
    reader = SimpleDirectoryReader(
        input_dir=str(docs_dir),
        recursive=True,
        required_exts=list(SUPPORTED_EXTENSIONS),
    )
    documents = reader.load_data()

    if not documents:
        print("❌  llama-index loaded 0 document nodes — check that your files are readable.")
        sys.exit(1)

    print(f"    ✅  Loaded {len(documents)} document chunk(s)")

    # ── Build and persist vector index ────────────────────────────────────────
    print("\n🔨  Building vector index (this may take a minute) …")
    index = VectorStoreIndex.from_documents(documents, show_progress=True)

    storage_dir.mkdir(parents=True, exist_ok=True)
    index.storage_context.persist(persist_dir=str(storage_dir))

    print(f"\n✅  Vector index saved to {storage_dir}")
    print("\nNext steps:")
    print("  1.  python server/mcp_server.py   ← start MCP server (separate terminal)")
    print("  2.  python main.py                ← run bug detection pipeline")


if __name__ == "__main__":
    main()
