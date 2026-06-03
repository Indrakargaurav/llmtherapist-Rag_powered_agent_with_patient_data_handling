"""
RAG MCP — tools for knowledge retrieval from vector DB (Chroma).
Used by the RAG Agent (Knowledge Agent / RAG component).
"""
from dotenv import load_dotenv
import os

load_dotenv() 
from __future__ import annotations

from fastmcp import FastMCP

try:
    from llmmcp.knowledge_tools import get_document_by_id as _get_document_by_id
    from llmmcp.knowledge_tools import semantic_search_kb as _semantic_search_kb
except ImportError:
    from knowledge_tools import get_document_by_id as _get_document_by_id
    from knowledge_tools import semantic_search_kb as _semantic_search_kb

mcp = FastMCP(name="knowledge-mcp")


@mcp.tool
def semantic_search_kb(query: str, k: int = 5):
    """Semantic search over the medical knowledge base collection."""
    return _semantic_search_kb(query, k)


@mcp.tool
def get_document_by_id(id: str):
    """Fetch a document by its id from the medical knowledge base."""
    return _get_document_by_id(id)


if __name__ == "__main__":
    mcp.run()
