# from huggingface_hub import snapshot_download
from pathlib import Path

from llama_index.embeddings.huggingface import HuggingFaceEmbedding
from llama_index.core import StorageContext, load_index_from_storage, Settings
from llama_index.core.retrievers import VectorIndexRetriever

import math
import os
from fastmcp import FastMCP

# ── Cross-platform paths ─────────────────────────────────────────────────────
_base = Path(__file__).parent          # server/
directory_path = str(_base / "embedding_model")
storage_path   = str(_base / "storage")

# To check if it exists AND is specifically a directory
if Path(directory_path).is_dir():
    print(f"The directory '{directory_path}' exists.")
else:
    print(f"Downloading 'embedding_model'.")
    model_id = "BAAI/bge-base-en-v1.5"
    local_dir = directory_path # Specify your desired directory
    # Uncomment the line below and install huggingface-hub to download the model:
    # from huggingface_hub import snapshot_download
    # snapshot_download(repo_id=model_id, local_dir=local_dir, local_dir_use_symlinks=False)


embed_model = HuggingFaceEmbedding(
    model_name=directory_path
)
Settings.embed_model = embed_model

storage_context = StorageContext.from_defaults(persist_dir=storage_path)
index = load_index_from_storage(storage_context=storage_context)
# Return only the top 3 chunks to comfortably fit within Groq's 12,000 TPM limit
retriever = VectorIndexRetriever(index=index, similarity_top_k=3)


mcp = FastMCP("ABH_Server")

@mcp.tool()
def add(a: int, b: int) -> int:
   print(f"Server received add request: {a}, {b}")
   return a + b

@mcp.tool()
def multiply(a: int, b: int) -> int:
   print(f"Server received multiply request: {a}, {b}")
   return a * b

@mcp.tool()
def sine(a: int) -> float:
    print(f"Server received sine request: {a}")
    radians = math.radians(a)  # Convert from degrees to radians
    result = math.sin(radians)
    print(f"Sine of {a} degrees (radians: {radians}): {result}")
    return result

@mcp.tool()
def list_files_and_folders() -> list:
    """
    Lists all files and directories in the current working directory.
    Returns:
        A list of strings, each representing a file or folder.
    """
    print("Server received request to list files and folders.")
    try:
        # Get all files and directories in the current working directory
        items = os.listdir(".")
        print(f"Files and Folders in Current Directory: {items}")
        return items
    except Exception as e:
        print(f"Error listing files and folders: {e}")
        return [f"Error: {str(e)}"]
    
@mcp.tool()
def search_documents(query: str) -> list:
    """
    Searches documents using vector similarity retrieval.
    
    Args:
        query (str): The search query string to find relevant documents.
        
    Returns:
        list: A list of dictionaries, each containing:
            - text (str): The retrieved document text content
            - score (float): The similarity score of the document to the query
    """
    print(f"Server received search_documents request: {query}")
    nodes = retriever.retrieve(query)
    return [{"text" : ele.get_text(), "score" : ele.get_score()} for ele in nodes]

if __name__ == "__main__":
   print("Starting MCP Server on port 8003 (SSE transport)...")
   mcp.run(transport="sse", port=8003)
#    mcp.run(transport="stdio")