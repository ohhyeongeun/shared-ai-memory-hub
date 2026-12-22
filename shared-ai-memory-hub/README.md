# Shared AI Memory Hub

**Gemini, ChatGPT, and Claude sharing a single local SQLite long-term memory database.**
Zero external Python dependencies — built strictly on Python 3 standard library (`sqlite3`, `http.server`, `json`).

## Features

- **Unified SQLite Database (`shared_memory.db`)**: WAL mode + `busy_timeout=5000` for safe concurrent reads/writes across multiple AI clients.
- **Full-Text + Korean Substring Search**: FTS5 virtual tables with triggers plus `LIKE` fallback for partial Hangul matching.
- **Claude Integration (MCP)**: Zero-dependency JSON-RPC 2.0 stdio MCP server (`mcp_server.py`) ready for Claude Desktop and Claude Code.
- **ChatGPT Integration (OpenAPI 3.1)**: Built-in `/openapi.json` schema and optional Bearer token auth (`SHARED_MEMORY_API_KEY`) for Custom GPT Actions.
- **Web Dashboard**: Filter conversations and memories by source (`all`, `gemini`, `chatgpt`, `claude`), promote conversations to long-term memory, search, and export JSON backups.
- **Official Export Importers**: Deduplicated import (`UNIQUE(source, external_id)`) of ChatGPT and Claude `conversations.json` exports.

- **Memory Index (`MEMORY.md`)**: The hub builds a short, size-capped table of contents of stored memories (one line per memory, grouped by category, with `#id` pointers) and hands it to agents at session start: MCP `initialize` instructions, resource `memory://index`, `GET /api/index`, `GET /MEMORY.md`, `python cli.py index`. Duplicates are merged, stale memories are grouped and demoted, and the index never exceeds `SHARED_MEMORY_INDEX_MAX_CHARS` (default 3000). Search is unchanged.

Korean documentation with details and the comparison experiment: [README.ko.md](README.ko.md).

## Quick Start

```bash
# Run web dashboard + REST API + /openapi.json
python server.py
```

Open `http://127.0.0.1:8000` in your browser.

### 1. Connect Claude Desktop (MCP)

On Windows PowerShell:

```powershell
.\setup_claude.ps1
```

Or merge `claude_desktop_config.example.json` into your `claude_desktop_config.json`, then restart Claude Desktop.

### 2. Connect ChatGPT (Custom GPT Actions)

On Windows PowerShell:

```powershell
.\start_chatgpt_server.ps1
```

In a second terminal, expose your local server via HTTPS:

```powershell
cloudflared tunnel --url http://127.0.0.1:8000
```

In ChatGPT **Create a GPT → Configure → Actions**:
1. Set Authentication to **API Key (Bearer)** using the generated token.
2. Import schema from `https://<your-tunnel>.trycloudflare.com/openapi.json`.

### 3. Import Existing Exports

```bash
python cli.py import-chatgpt chatgpt_conversations.json
python cli.py import-claude claude_conversations.json
```

### 4. Memory Index

```bash
python cli.py index                 # print MEMORY.md
python cli.py index --rebuild       # regenerate now
python cli.py index --write MEMORY.md
python cli.py show 12               # open memory #12 in full
```

MCP clients that support server `instructions` receive the index automatically on connect
(set `SHARED_MEMORY_INJECT_INDEX=0` to turn this off). Others can call `get_shared_context`,
`get_memory_index` or read the `memory://index` resource. For ChatGPT Actions, tell the GPT to call
`getMemoryIndex` at the start of each conversation.

The dashboard asks for the API key on the first 401 and keeps it in this browser's localStorage
(use the **API 키** button to change or clear it).

### Windows PowerShell 5.1 and BOM

Windows PowerShell 5.1 writes a BOM with `Set-Content -Encoding UTF8` / `Out-File -Encoding utf8`,
and UTF-16 with `>`. A BOM in `claude_desktop_config.json` can stop Claude Desktop from reading it.
`setup_claude.ps1` now writes UTF-8 without BOM. To write a config by hand:

```powershell
[System.IO.File]::WriteAllText($path, $json, (New-Object System.Text.UTF8Encoding $false))
```

The hub itself accepts a BOM in imported JSON files, REST request bodies and MCP input.

## Security Notice

Index lines are placed into every connected agent's prompt. Do not store untrusted text as a
shared memory summary; use `visibility: private` for agent-specific notes.



`.gitignore` excludes `*.db`, `*.db-wal`, `*.db-shm`, `.env`, and `*conversations.json` so your personal chats and memories are never accidentally committed to a public repository.

## Running Tests

```bash
python -m unittest discover -s tests -v
```

## License

MIT — see [LICENSE](LICENSE).
