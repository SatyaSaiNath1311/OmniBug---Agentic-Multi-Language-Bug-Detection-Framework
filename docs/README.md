# SmartRDI Documentation Corpus

Place your **SmartRDI documentation files** here before running `scripts/index_docs.py`.

## Supported Formats

| Format | Extensions |
|---|---|
| PDF | `.pdf` |
| HTML | `.html`, `.htm` |
| Markdown | `.md` |
| Plain text | `.txt` |

Subdirectories are supported — the indexer recurses into them automatically.

## Steps

```bash
# 1. Drop your SmartRDI doc files into this directory, e.g.:
#    docs/SmartRDI_API_Reference.pdf
#    docs/SmartRDI_UserGuide.html

# 2. Index them (run once, then re-run whenever docs change):
python scripts/index_docs.py

# 3. Start the MCP server (in a separate terminal):
python server/mcp_server.py

# 4. Run the pipeline:
python main.py
```

> **Note:** `scripts/index_docs.py` overwrites `server/storage/` with the new index.
> The pipeline reads from the same storage — no restart of the MCP server needed
> after re-indexing, as long as you restart it once.
