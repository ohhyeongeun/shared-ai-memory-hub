"""Zero-dependency MCP (Model Context Protocol) stdio server for Claude & MCP clients.

Uses JSON-RPC 2.0 over stdin/stdout so it runs with Python 3 standard library alone.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from shared_db import DEFAULT_DB_PATH, SharedMemoryDB

DB_PATH = Path(os.environ.get("SHARED_MEMORY_DB_PATH", str(DEFAULT_DB_PATH)))
db = SharedMemoryDB(DB_PATH)

TOOLS = [
    {
        "name": "save_memory",
        "description": "Save a fact, decision, preference, or summary to the shared long-term SQLite memory (visible to Gemini, ChatGPT, and Claude).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "summary": {"type": "string", "description": "Short 1-line summary"},
                "content": {"type": "string", "description": "Detailed memory text"},
                "source_agent": {"type": "string", "default": "claude", "description": "claude | chatgpt | gemini | shared"},
                "category": {"type": "string", "default": "general", "description": "fact | preference | project | decision | goal | general"},
                "importance": {"type": "integer", "minimum": 1, "maximum": 5, "default": 4},
                "tags": {"type": "string", "default": ""},
            },
            "required": ["summary", "content"],
        },
    },
    {
        "name": "search_memories",
        "description": "Search shared long-term memories and past conversations from Gemini, ChatGPT, and Claude.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search keyword (Korean or English)"},
                "source": {"type": "string", "description": "Optional filter: all | gemini | chatgpt | claude"},
                "limit": {"type": "integer", "default": 10},
            },
            "required": ["query"],
        },
    },
    {
        "name": "get_shared_context",
        "description": "Retrieve formatted shared long-term memory context ready to ground the current answer.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "default": ""},
                "limit": {"type": "integer", "default": 8},
            },
        },
    },
    {
        "name": "save_conversation_note",
        "description": "Save a conversation turn or transcript into the shared SQLite conversations/messages tables.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "source": {"type": "string", "default": "claude"},
                "role": {"type": "string", "enum": ["user", "assistant", "system"], "default": "user"},
                "content": {"type": "string"},
            },
            "required": ["title", "content"],
        },
    },
    {
        "name": "get_stats",
        "description": "Get counts of shared conversations, messages, and long-term memories across all AI agents.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _handle_tool_call(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name == "save_memory":
        res = db.save_memory(
            summary=args["summary"],
            content=args["content"],
            source_agent=args.get("source_agent", "claude"),
            category=args.get("category", "general"),
            importance=int(args.get("importance", 4)),
            tags=args.get("tags", ""),
        )
        return {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=2)}]}
    if name == "search_memories":
        res = db.search(args["query"], source=args.get("source"), limit=int(args.get("limit", 10)))
        return {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=2)}]}
    if name == "get_shared_context":
        ctx = db.build_shared_context(args.get("query", ""), limit=int(args.get("limit", 8)))
        return {"content": [{"type": "text", "text": ctx or "(저장된 공용 장기기억이 없습니다.)"}]}
    if name == "save_conversation_note":
        conv, _ = db.create_or_get_conversation(title=args["title"], source=args.get("source", "claude"))
        msg = db.add_message(conv["id"], args.get("role", "user"), args["content"], source=args.get("source", "claude"))
        return {"content": [{"type": "text", "text": json.dumps({"conversation": conv, "message": msg}, ensure_ascii=False, indent=2)}]}
    if name == "get_stats":
        return {"content": [{"type": "text", "text": json.dumps(db.get_stats(), ensure_ascii=False, indent=2)}]}
    raise ValueError(f"Unknown tool: {name}")


def handle_request(req: dict[str, Any]) -> dict[str, Any] | None:
    method = req.get("method")
    req_id = req.get("id")
    params = req.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "shared-ai-memory-hub", "version": "1.0.0"},
            },
        }
    if method == "notifications/initialized":
        return None
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        try:
            result = _handle_tool_call(params.get("name", ""), params.get("arguments") or {})
            return {"jsonrpc": "2.0", "id": req_id, "result": result}
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"isError": True, "content": [{"type": "text", "text": str(exc)}]},
            }
    if req_id is None:
        return None
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = handle_request(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
