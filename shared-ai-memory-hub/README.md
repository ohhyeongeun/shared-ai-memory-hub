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

## Security Notice

`.gitignore` excludes `*.db`, `*.db-wal`, `*.db-shm`, `.env`, and `*conversations.json` so your personal chats and memories are never accidentally committed to a public repository.

## Running Tests

```bash
python -m unittest discover -s tests -v
```

## License

MIT — see [LICENSE](LICENSE).
