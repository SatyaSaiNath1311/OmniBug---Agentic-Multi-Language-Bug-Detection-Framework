# OmniBug: Agentic Multi-Language Bug Detection Framework

OmniBug is a high-speed, multi-language static analysis tool driven by cascading Large Language Model (LLM) agents. By combining language-specific heuristics with external documentation via the Model Context Protocol (MCP), it accurately detects, categorizes, and explains complex bugs across a wide range of programming languages.

## 🚀 Features

* **Multi-Language Support:** Automatically detects and analyzes code in Python, Java, JavaScript, TypeScript, Go, Rust, C, C++, SQL, and domain-specific languages (e.g., SmartRDI).
* **Dual-Agent Architecture:**
  * **Agent 1 (Detector):** Pinpoints the exact line and category of a bug.
  * **Agent 2 (Describer):** Generates clear, human-readable explanations of *why* the bug occurs and how to fix it.
* **Cascading Model Fallback:** Uses lightning-fast models (like `llama-3.1-8b-instant`) as the primary engine for high throughput, seamlessly falling back to heavier models (like `llama-3.3-70b-versatile`) if rate limits are hit.
* **Retrieval-Augmented Generation (RAG):** Integrates with a local FastMCP server to retrieve domain-specific documentation, ensuring the agents have up-to-date context for niche APIs and hardware constraints.
* **Comprehensive Bug Categorization:** Classifies issues into 10 distinct categories, including `concurrency_error`, `null_reference`, `resource_leak`, `type_error`, and `api_misuse`.

---

## 🛠️ Installation

1. **Clone the repository:**
   ```bash
   git clone https://github.com/SatyaSaiNath1311/OmniBug---Agentic-Multi-Language-Bug-Detection-Framework.git
   cd OmniBug---Agentic-Multi-Language-Bug-Detection-Framework
   ```

2. **Set up a virtual environment (recommended):**
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   ```

3. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure API Keys:**
   Create a `.env` file in the root directory and add your Groq API key:
   ```env
   GROQ_API_KEY=gsk_your_api_key_here
   ```

---

## 💻 Usage

### 1. (Optional) Start the MCP Server
If you are analyzing code that relies on proprietary or domain-specific documentation (like SmartRDI), start the MCP server in a separate terminal. (If you skip this, the pipeline will still run using the LLM's built-in knowledge).

```bash
python3 server/mcp_server.py
```

### 2. Run the Pipeline
Run the main orchestrator, pointing it to your CSV of code samples. 

```bash
# Run on the multi-language sample dataset
python3 main.py --samples samples_multilang.csv --output output/multilang_report.csv
```

### 3. Review the Output
The system will display a live progress bar and print detected bugs to the console. Once finished, a detailed CSV report is saved to the `output/` directory and a summary chart is displayed:

```text
📊  BUG DETECTION SUMMARY
══════════════════════════════════════════════════════════════
  Samples processed  : 11
  Total bugs found   : 39

  Bugs by category:
    argument_error           9  ████████████████
    identifier_error         3  █████
    range_violation          1  █

  ✅  Output saved to: output/multilang_report.csv
```

---

## 📂 Project Structure

```
├── agents/
│   ├── bug_detector.py      # Agent 1: Identifies bug lines & categories
│   ├── bug_describer.py     # Agent 2: Generates natural language explanations
│   ├── lang_prompts.py      # Registry of language heuristics & system prompts
│   └── schemas.py           # Pydantic models for structured JSON output
├── pipeline/
│   └── orchestrator.py      # Main pipeline: data loading, routing, throttling
├── server/
│   └── mcp_server.py        # FastMCP server for documentation retrieval
├── main.py                  # CLI entry point
├── samples_multilang.csv    # Demo dataset (Python, Java, JS, Go, SmartRDI)
└── requirements.txt         # Project dependencies
```

---

## 🤖 Supported Bug Categories
The agents classify identified issues into the following standard categories:
- `api_misuse` - Incorrect usage of a framework or library API.
- `argument_error` - Passing wrong types, values, or units to a function.
- `concurrency_error` - Race conditions, deadlocks, or unsafe state sharing.
- `identifier_error` - Typos in variable/method names or accessing undefined properties.
- `logic_error` - Flaws in conditionals, loops, or algorithmic logic (e.g., off-by-one).
- `null_reference` - Dereferencing potentially null or undefined variables.
- `range_violation` - Values falling outside acceptable bounds (hardware or software constraints).
- `resource_leak` - Failing to close files, sockets, or database connections.
- `syntax_error` - Invalid syntax, missing brackets, or uncompilable code.
- `type_error` - Invalid type casting or unsafe coercion (e.g., `==` vs `===` in JS).

---
*Built with [Groq](https://groq.com/) and [FastMCP](https://github.com/jlowin/fastmcp).*
