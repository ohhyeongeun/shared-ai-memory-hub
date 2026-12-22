"""Shared SQLite database engine for Gemini, ChatGPT, and Claude."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "shared_memory.db"
VALID_SOURCES = {"gemini", "chatgpt", "claude", "manual", "api", "mcp"}


def now_iso(ts: float | int | None = None) -> str:
    if ts is None:
        return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    return datetime.fromtimestamp(float(ts), tz=timezone.utc).astimezone().isoformat(timespec="seconds")


class SharedMemoryDB:
    def __init__(self, db_path: str | Path = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        return conn

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source TEXT NOT NULL DEFAULT 'manual',
                    external_id TEXT,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    UNIQUE(source, external_id)
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id INTEGER NOT NULL,
                    source TEXT NOT NULL DEFAULT 'manual',
                    external_id TEXT,
                    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system', 'tool')),
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    token_estimate INTEGER NOT NULL DEFAULT 0,
                    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
                    UNIQUE(conversation_id, external_id)
                );

                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_agent TEXT NOT NULL DEFAULT 'shared',
                    visibility TEXT NOT NULL DEFAULT 'shared' CHECK (visibility IN ('shared', 'private')),
                    category TEXT NOT NULL DEFAULT 'general',
                    summary TEXT NOT NULL,
                    content TEXT NOT NULL,
                    importance INTEGER NOT NULL DEFAULT 3 CHECK (importance BETWEEN 1 AND 5),
                    tags TEXT NOT NULL DEFAULT '',
                    source_conversation_id INTEGER,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_accessed_at TEXT,
                    access_count INTEGER NOT NULL DEFAULT 0,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    FOREIGN KEY (source_conversation_id) REFERENCES conversations(id) ON DELETE SET NULL
                );

                CREATE TABLE IF NOT EXISTS sync_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source TEXT NOT NULL,
                    action TEXT NOT NULL,
                    items_added INTEGER NOT NULL DEFAULT 0,
                    items_skipped INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT ''
                );

                CREATE INDEX IF NOT EXISTS idx_conversations_source
                    ON conversations(source, updated_at DESC);
                CREATE INDEX IF NOT EXISTS idx_messages_conversation_id
                    ON messages(conversation_id);
                CREATE INDEX IF NOT EXISTS idx_memories_active_importance
                    ON memories(is_active, importance DESC, updated_at DESC);
                CREATE INDEX IF NOT EXISTS idx_memories_source_agent
                    ON memories(source_agent, category);

                CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
                    content,
                    content='messages',
                    content_rowid='id'
                );

                CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
                    summary,
                    content,
                    tags,
                    content='memories',
                    content_rowid='id'
                );

                CREATE TRIGGER IF NOT EXISTS trg_messages_ai AFTER INSERT ON messages BEGIN
                    INSERT INTO messages_fts(rowid, content) VALUES (new.id, new.content);
                END;
                CREATE TRIGGER IF NOT EXISTS trg_messages_ad AFTER DELETE ON messages BEGIN
                    INSERT INTO messages_fts(messages_fts, rowid, content) VALUES ('delete', old.id, old.content);
                END;
                CREATE TRIGGER IF NOT EXISTS trg_messages_au AFTER UPDATE ON messages BEGIN
                    INSERT INTO messages_fts(messages_fts, rowid, content) VALUES ('delete', old.id, old.content);
                    INSERT INTO messages_fts(rowid, content) VALUES (new.id, new.content);
                END;

                CREATE TRIGGER IF NOT EXISTS trg_memories_ai AFTER INSERT ON memories BEGIN
                    INSERT INTO memories_fts(rowid, summary, content, tags) VALUES (new.id, new.summary, new.content, new.tags);
                END;
                CREATE TRIGGER IF NOT EXISTS trg_memories_ad AFTER DELETE ON memories BEGIN
                    INSERT INTO memories_fts(memories_fts, rowid, summary, content, tags) VALUES ('delete', old.id, old.summary, old.content, old.tags);
                END;
                CREATE TRIGGER IF NOT EXISTS trg_memories_au AFTER UPDATE ON memories BEGIN
                    INSERT INTO memories_fts(memories_fts, rowid, summary, content, tags) VALUES ('delete', old.id, old.summary, old.content, old.tags);
                    INSERT INTO memories_fts(rowid, summary, content, tags) VALUES (new.id, new.summary, new.content, new.tags);
                END;
                """
            )

    @staticmethod
    def _estimate_tokens(text: str) -> int:
        return max(1, round(len(text) / 2.5))

    @staticmethod
    def _row_to_conversation(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        raw_meta = data.pop("metadata_json", "{}")
        try:
            data["metadata"] = json.loads(raw_meta)
        except json.JSONDecodeError:
            data["metadata"] = {}
        return data

    def create_or_get_conversation(
        self,
        title: str,
        source: str = "manual",
        external_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        created_at: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        src = source.strip().lower() or "manual"
        now = created_at or now_iso()
        meta_json = json.dumps(metadata or {}, ensure_ascii=False)
        with self.connect() as conn:
            if external_id:
                existing = conn.execute(
                    "SELECT * FROM conversations WHERE source = ? AND external_id = ?",
                    (src, external_id),
                ).fetchone()
                if existing:
                    return self._row_to_conversation(existing), False
            cur = conn.execute(
                """
                INSERT INTO conversations (source, external_id, title, created_at, updated_at, metadata_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (src, external_id, title.strip() or "새 대화", now, now, meta_json),
            )
            row = conn.execute(
                "SELECT * FROM conversations WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
        return self._row_to_conversation(row), True

    def list_conversations(self, source: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        params: list[Any] = []
        where = ""
        if source and source != "all":
            where = "WHERE c.source = ?"
            params.append(source.lower())
        params.append(limit)
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT
                    c.*,
                    COUNT(m.id) AS message_count
                FROM conversations c
                LEFT JOIN messages m ON m.conversation_id = c.id
                {where}
                GROUP BY c.id
                ORDER BY c.updated_at DESC, c.id DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
        return [self._row_to_conversation(r) for r in rows]

    def get_conversation(self, conversation_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            conv = conn.execute(
                "SELECT * FROM conversations WHERE id = ?", (conversation_id,)
            ).fetchone()
            if not conv:
                return None
            msgs = conn.execute(
                "SELECT * FROM messages WHERE conversation_id = ? ORDER BY id ASC",
                (conversation_id,),
            ).fetchall()
            mems = conn.execute(
                "SELECT * FROM memories WHERE source_conversation_id = ? AND is_active = 1 ORDER BY importance DESC",
                (conversation_id,),
            ).fetchall()
        data = self._row_to_conversation(conv)
        data["messages"] = [dict(m) for m in msgs]
        data["memories"] = [dict(m) for m in mems]
        return data

    def delete_conversation(self, conversation_id: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
            return cur.rowcount > 0

    def add_message(
        self,
        conversation_id: int,
        role: str,
        content: str,
        source: str = "manual",
        external_id: str | None = None,
        created_at: str | None = None,
    ) -> dict[str, Any] | None:
        if role not in {"user", "assistant", "system", "tool"}:
            role = "user"
        text = content.strip()
        if not text:
            return None
        ts = created_at or now_iso()
        tokens = self._estimate_tokens(text)
        with self.connect() as conn:
            if external_id:
                existing = conn.execute(
                    "SELECT * FROM messages WHERE conversation_id = ? AND external_id = ?",
                    (conversation_id, external_id),
                ).fetchone()
                if existing:
                    return dict(existing)
            cur = conn.execute(
                """
                INSERT INTO messages (conversation_id, source, external_id, role, content, created_at, token_estimate)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (conversation_id, source.lower(), external_id, role, text, ts, tokens),
            )
            conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (ts, conversation_id),
            )
            row = conn.execute("SELECT * FROM messages WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)

    def save_memory(
        self,
        summary: str,
        content: str,
        source_agent: str = "shared",
        category: str = "general",
        importance: int = 3,
        tags: str = "",
        visibility: str = "shared",
        source_conversation_id: int | None = None,
    ) -> dict[str, Any]:
        now = now_iso()
        importance = max(1, min(5, int(importance)))
        vis = visibility if visibility in {"shared", "private"} else "shared"
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO memories (
                    source_agent, visibility, category, summary, content, importance,
                    tags, source_conversation_id, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source_agent.strip().lower() or "shared",
                    vis,
                    category.strip() or "general",
                    summary.strip(),
                    content.strip(),
                    importance,
                    tags.strip(),
                    source_conversation_id,
                    now,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM memories WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)

    def promote_conversation(
        self,
        conversation_id: int,
        summary: str | None = None,
        category: str = "project",
        importance: int = 4,
        tags: str = "",
        source_agent: str | None = None,
    ) -> dict[str, Any]:
        conv = self.get_conversation(conversation_id)
        if not conv:
            raise ValueError(f"Conversation {conversation_id} not found")
        transcript = "\n".join(f"[{m['role']}] {m['content']}" for m in conv["messages"]).strip()
        if not transcript:
            raise ValueError("Conversation has no messages")
        return self.save_memory(
            summary=(summary or f"[{conv['source']}] {conv['title']} 핵심 내용").strip(),
            content=transcript,
            source_agent=source_agent or conv["source"],
            category=category,
            importance=importance,
            tags=tags or conv["source"],
            source_conversation_id=conversation_id,
        )

    def list_memories(
        self,
        source_agent: str | None = None,
        category: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses = ["is_active = 1"]
        params: list[Any] = []
        if source_agent and source_agent != "all":
            clauses.append("source_agent = ?")
            params.append(source_agent.lower())
        if category:
            clauses.append("category = ?")
            params.append(category)
        params.append(limit)
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM memories
                WHERE {' AND '.join(clauses)}
                ORDER BY importance DESC, updated_at DESC, id DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
        return [dict(r) for r in rows]

    def update_memory(self, memory_id: int, fields: dict[str, Any]) -> dict[str, Any] | None:
        allowed = {"category", "summary", "content", "importance", "tags", "visibility", "is_active"}
        updates = {k: v for k, v in fields.items() if k in allowed}
        if not updates:
            with self.connect() as conn:
                r = conn.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
                return dict(r) if r else None
        if "importance" in updates:
            updates["importance"] = max(1, min(5, int(updates["importance"])))
        updates["updated_at"] = now_iso()
        set_sql = ", ".join(f"{k} = ?" for k in updates)
        params = list(updates.values()) + [memory_id]
        with self.connect() as conn:
            cur = conn.execute(f"UPDATE memories SET {set_sql} WHERE id = ?", params)
            if cur.rowcount == 0:
                return None
            row = conn.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
        return dict(row)

    def delete_memory(self, memory_id: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            return cur.rowcount > 0

    def search(self, query: str, source: str | None = None, limit: int = 20) -> dict[str, list[dict[str, Any]]]:
        q = query.strip()
        if not q:
            return {"memories": self.list_memories(source_agent=source, limit=limit), "messages": []}

        like_q = f"%{q}%"
        src_filter = source.lower() if source and source != "all" else None

        with self.connect() as conn:
            mem_rows: list[sqlite3.Row] = []
            try:
                sql = """
                    SELECT m.* FROM memories m
                    JOIN memories_fts f ON m.id = f.rowid
                    WHERE memories_fts MATCH ? AND m.is_active = 1
                """
                params: list[Any] = [q]
                if src_filter:
                    sql += " AND m.source_agent = ?"
                    params.append(src_filter)
                sql += " ORDER BY m.importance DESC, rank LIMIT ?"
                params.append(limit)
                mem_rows = conn.execute(sql, params).fetchall()
            except sqlite3.OperationalError:
                mem_rows = []

            if len(mem_rows) < limit:
                seen = {r["id"] for r in mem_rows}
                sql = """
                    SELECT * FROM memories
                    WHERE is_active = 1
                      AND (summary LIKE ? OR content LIKE ? OR tags LIKE ? OR category LIKE ?)
                """
                params = [like_q, like_q, like_q, like_q]
                if src_filter:
                    sql += " AND source_agent = ?"
                    params.append(src_filter)
                sql += " ORDER BY importance DESC, updated_at DESC LIMIT ?"
                params.append(limit)
                for r in conn.execute(sql, params).fetchall():
                    if r["id"] not in seen:
                        mem_rows.append(r)
                        seen.add(r["id"])
                    if len(mem_rows) >= limit:
                        break

            msg_rows: list[sqlite3.Row] = []
            try:
                sql = """
                    SELECT msg.*, c.title AS conversation_title
                    FROM messages msg
                    JOIN messages_fts f ON msg.id = f.rowid
                    JOIN conversations c ON c.id = msg.conversation_id
                    WHERE messages_fts MATCH ?
                """
                params = [q]
                if src_filter:
                    sql += " AND msg.source = ?"
                    params.append(src_filter)
                sql += " ORDER BY msg.id DESC LIMIT ?"
                params.append(limit)
                msg_rows = conn.execute(sql, params).fetchall()
            except sqlite3.OperationalError:
                msg_rows = []

            if len(msg_rows) < limit:
                seen_m = {r["id"] for r in msg_rows}
                sql = """
                    SELECT msg.*, c.title AS conversation_title
                    FROM messages msg
                    JOIN conversations c ON c.id = msg.conversation_id
                    WHERE (msg.content LIKE ? OR c.title LIKE ?)
                """
                params = [like_q, like_q]
                if src_filter:
                    sql += " AND msg.source = ?"
                    params.append(src_filter)
                sql += " ORDER BY msg.id DESC LIMIT ?"
                params.append(limit)
                for r in conn.execute(sql, params).fetchall():
                    if r["id"] not in seen_m:
                        msg_rows.append(r)
                        seen_m.add(r["id"])
                    if len(msg_rows) >= limit:
                        break

        return {
            "memories": [dict(r) for r in mem_rows],
            "messages": [dict(r) for r in msg_rows],
        }

    def build_shared_context(self, query: str = "", limit: int = 8) -> str:
        items = self.search(query, limit=limit)["memories"] if query.strip() else self.list_memories(limit=limit)
        if not items:
            return ""
        ts = now_iso()
        with self.connect() as conn:
            for item in items:
                conn.execute(
                    "UPDATE memories SET last_accessed_at = ?, access_count = access_count + 1 WHERE id = ?",
                    (ts, item["id"]),
                )
        lines = ["### 공용 장기기억 (Gemini / ChatGPT / Claude)"]
        for m in items:
            tag_str = f" | 태그: {m['tags']}" if m.get("tags") else ""
            lines.append(
                f"- [{m['source_agent']} · {m['category']} · 중요도 {m['importance']}{tag_str}] {m['summary']}\n  {m['content']}"
            )
        return "\n".join(lines)

    def import_chatgpt_export(self, data: list[dict[str, Any]]) -> dict[str, int]:
        """Import ChatGPT official conversations.json export with deduplication."""
        added_convs = 0
        skipped_convs = 0
        added_msgs = 0

        for item in data:
            ext_id = str(item.get("id") or item.get("conversation_id") or "")
            title = item.get("title") or "ChatGPT 대화"
            created = now_iso(item.get("create_time")) if item.get("create_time") else now_iso()
            conv, is_new = self.create_or_get_conversation(
                title=title,
                source="chatgpt",
                external_id=ext_id or None,
                metadata={"imported_from": "chatgpt_export"},
                created_at=created,
            )
            if is_new:
                added_convs += 1
            else:
                skipped_convs += 1

            mapping = item.get("mapping") or {}
            # Walk nodes sorted by create_time
            nodes = []
            for node_id, node in mapping.items():
                msg = (node or {}).get("message")
                if not msg:
                    continue
                author = (msg.get("author") or {}).get("role") or "user"
                if author not in {"user", "assistant", "system", "tool"}:
                    continue
                content_obj = msg.get("content") or {}
                parts = content_obj.get("parts") or []
                text = "\n".join(str(p) for p in parts if isinstance(p, str)).strip()
                if not text:
                    continue
                ctime = msg.get("create_time") or 0
                nodes.append((float(ctime), node_id, author, text))

            nodes.sort(key=lambda x: x[0])
            for ctime, node_id, role, text in nodes:
                ts = now_iso(ctime) if ctime else created
                if self.add_message(conv["id"], role, text, source="chatgpt", external_id=node_id, created_at=ts):
                    added_msgs += 1

        self._log_sync("chatgpt", "import_export", added_convs, skipped_convs, f"messages={added_msgs}")
        return {"added_conversations": added_convs, "skipped_conversations": skipped_convs, "added_messages": added_msgs}

    def import_claude_export(self, data: list[dict[str, Any]]) -> dict[str, int]:
        """Import Claude official conversations.json export with deduplication."""
        added_convs = 0
        skipped_convs = 0
        added_msgs = 0

        for item in data:
            ext_id = str(item.get("uuid") or item.get("id") or "")
            title = item.get("name") or "Claude 대화"
            created = item.get("created_at") or now_iso()
            conv, is_new = self.create_or_get_conversation(
                title=title,
                source="claude",
                external_id=ext_id or None,
                metadata={"imported_from": "claude_export"},
                created_at=created,
            )
            if is_new:
                added_convs += 1
            else:
                skipped_convs += 1

            for msg in item.get("chat_messages") or []:
                sender = (msg.get("sender") or "human").lower()
                role = "user" if sender in {"human", "user"} else "assistant"
                text = (msg.get("text") or "").strip()
                if not text and isinstance(msg.get("content"), list):
                    text = "\n".join(
                        str(c.get("text", "")) for c in msg["content"] if isinstance(c, dict)
                    ).strip()
                if not text:
                    continue
                m_ext = str(msg.get("uuid") or "") or None
                m_ts = msg.get("created_at") or created
                if self.add_message(conv["id"], role, text, source="claude", external_id=m_ext, created_at=m_ts):
                    added_msgs += 1

        self._log_sync("claude", "import_export", added_convs, skipped_convs, f"messages={added_msgs}")
        return {"added_conversations": added_convs, "skipped_conversations": skipped_convs, "added_messages": added_msgs}

    def _log_sync(self, source: str, action: str, added: int, skipped: int, note: str = "") -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO sync_logs (source, action, items_added, items_skipped, created_at, note)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (source, action, added, skipped, now_iso(), note),
            )

    def get_stats(self) -> dict[str, Any]:
        with self.connect() as conn:
            by_source = [
                dict(r)
                for r in conn.execute(
                    "SELECT source, COUNT(*) AS count FROM conversations GROUP BY source ORDER BY count DESC"
                ).fetchall()
            ]
            mem_by_agent = [
                dict(r)
                for r in conn.execute(
                    "SELECT source_agent, COUNT(*) AS count FROM memories WHERE is_active = 1 GROUP BY source_agent ORDER BY count DESC"
                ).fetchall()
            ]
            total_convs = conn.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
            total_msgs = conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
            total_mems = conn.execute("SELECT COUNT(*) FROM memories WHERE is_active = 1").fetchone()[0]
        return {
            "db_path": str(self.db_path),
            "db_size_bytes": self.db_path.stat().st_size if self.db_path.exists() else 0,
            "conversations": total_convs,
            "messages": total_msgs,
            "memories": total_mems,
            "conversations_by_source": by_source,
            "memories_by_agent": mem_by_agent,
        }

    def export_all(self) -> dict[str, Any]:
        with self.connect() as conn:
            conversations = [
                self._row_to_conversation(r)
                for r in conn.execute("SELECT * FROM conversations ORDER BY id ASC").fetchall()
            ]
            messages = [dict(r) for r in conn.execute("SELECT * FROM messages ORDER BY id ASC").fetchall()]
            memories = [dict(r) for r in conn.execute("SELECT * FROM memories ORDER BY id ASC").fetchall()]
            sync_logs = [dict(r) for r in conn.execute("SELECT * FROM sync_logs ORDER BY id DESC LIMIT 50").fetchall()]
        return {
            "exported_at": now_iso(),
            "conversations": conversations,
            "messages": messages,
            "memories": memories,
            "sync_logs": sync_logs,
        }
