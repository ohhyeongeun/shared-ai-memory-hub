"""CLI for importing ChatGPT/Claude exports and managing shared_memory.db."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from shared_db import DEFAULT_DB_PATH, SharedMemoryDB


def main() -> None:
    parser = argparse.ArgumentParser(description="Gemini·ChatGPT·Claude 공용 SQLite 메모리 CLI")
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH))
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("stats", help="공용 DB 통계 출력")

    p_imp = sub.add_parser("import-chatgpt", help="ChatGPT 내보내기 conversations.json 가져오기")
    p_imp.add_argument("json_file")

    p_imp_c = sub.add_parser("import-claude", help="Claude 내보내기 conversations.json 가져오기")
    p_imp_c.add_argument("json_file")

    p_mem = sub.add_parser("remember", help="공용 장기기억 저장")
    p_mem.add_argument("summary")
    p_mem.add_argument("content")
    p_mem.add_argument("--agent", default="shared")
    p_mem.add_argument("--category", default="general")
    p_mem.add_argument("--importance", type=int, default=4)
    p_mem.add_argument("--tags", default="")

    p_search = sub.add_parser("search", help="전체 AI 공용 검색")
    p_search.add_argument("query")
    p_search.add_argument("--source", default="all")

    args = parser.parse_args()
    db = SharedMemoryDB(args.db)

    if args.cmd == "stats":
        print(json.dumps(db.get_stats(), ensure_ascii=False, indent=2))
    elif args.cmd == "import-chatgpt":
        data = json.loads(Path(args.json_file).read_text(encoding="utf-8"))
        print(json.dumps(db.import_chatgpt_export(data), ensure_ascii=False, indent=2))
    elif args.cmd == "import-claude":
        data = json.loads(Path(args.json_file).read_text(encoding="utf-8"))
        print(json.dumps(db.import_claude_export(data), ensure_ascii=False, indent=2))
    elif args.cmd == "remember":
        print(json.dumps(db.save_memory(args.summary, args.content, args.agent, args.category, args.importance, args.tags), ensure_ascii=False, indent=2))
    elif args.cmd == "search":
        print(json.dumps(db.search(args.query, source=args.source), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
