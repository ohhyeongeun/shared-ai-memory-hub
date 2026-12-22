"""Automated unit tests for shared-ai-memory-hub."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import make_handler  # noqa: E402
from shared_db import SharedMemoryDB  # noqa: E402


class SharedMemoryHubTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test_shared.db"
        self.db = SharedMemoryDB(self.db_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_conversation_memory_and_search(self) -> None:
        conv, created = self.db.create_or_get_conversation(
            title="SQLite 메모리 설계",
            source="gemini",
            external_id="g-1",
        )
        self.assertTrue(created)
        self.db.add_message(conv["id"], "user", "장기기억을 공유하고 싶어요", source="gemini", external_id="m1")
        self.db.add_message(conv["id"], "assistant", "SQLite WAL 모드로 공유 가능합니다", source="gemini", external_id="m2")
        self.db.promote_conversation(conv["id"], summary="SQLite 공용 설계", category="project", importance=5)

        res_en = self.db.search("SQLite")
        res_ko = self.db.search("장기기억")
        self.assertGreaterEqual(len(res_en["memories"]), 1)
        self.assertGreaterEqual(len(res_ko["messages"]), 1)

        ctx = self.db.build_shared_context("SQLite", limit=3)
        self.assertIn("SQLite 공용 설계", ctx)

    def test_export_importers_deduplicate(self) -> None:
        chatgpt = [{
            "id": "cg-1",
            "title": "ChatGPT Test",
            "create_time": 1766380000,
            "mapping": {
                "n1": {"message": {"author": {"role": "user"}, "content": {"parts": ["Hello"]}, "create_time": 1766380001}},
                "n2": {"message": {"author": {"role": "assistant"}, "content": {"parts": ["Hi!"]}, "create_time": 1766380002}},
            },
        }]
        claude = [{
            "uuid": "cl-1",
            "name": "Claude Test",
            "created_at": "2026-12-22T16:30:00+09:00",
            "chat_messages": [
                {"uuid": "cm-1", "sender": "human", "text": "안녕"},
                {"uuid": "cm-2", "sender": "assistant", "text": "안녕하세요"},
            ],
        }]
        first = self.db.import_chatgpt_export(chatgpt)
        second = self.db.import_chatgpt_export(chatgpt)
        cl = self.db.import_claude_export(claude)

        self.assertEqual(first["added_conversations"], 1)
        self.assertEqual(first["added_messages"], 2)
        self.assertEqual(second["added_conversations"], 0)
        self.assertEqual(second["skipped_conversations"], 1)
        self.assertEqual(cl["added_conversations"], 1)
        self.assertEqual(cl["added_messages"], 2)

    def test_mcp_stdio_server(self) -> None:
        payload = "\n".join([
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}),
            json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "get_stats", "arguments": {}}}),
        ]) + "\n"
        proc = subprocess.run(
            [sys.executable, str(ROOT / "mcp_server.py")],
            input=payload,
            text=True,
            capture_output=True,
            env={"SHARED_MEMORY_DB_PATH": str(self.db_path)},
            check=True,
        )
        lines = [json.loads(line) for line in proc.stdout.strip().splitlines()]
        self.assertEqual(len(lines), 3)
        names = {t["name"] for t in lines[1]["result"]["tools"]}
        self.assertTrue({"save_memory", "search_memories", "get_shared_context", "save_conversation_note",
                         "get_stats", "get_memory_index", "get_memory"} <= names)
        self.assertIn("conversations", lines[2]["result"]["content"][0]["text"])

    def test_http_openapi_and_bearer_auth(self) -> None:
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.db, api_key="test-token"))
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/openapi.json") as r:
                spec = json.loads(r.read().decode("utf-8"))
                self.assertEqual(spec["openapi"], "3.1.0")
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/stats")
            self.assertEqual(ctx.exception.code, 401)
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/stats",
                headers={"Authorization": "Bearer test-token"},
            )
            with urllib.request.urlopen(req) as r:
                data = json.loads(r.read().decode("utf-8"))
                self.assertEqual(data["conversations"], 0)
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
