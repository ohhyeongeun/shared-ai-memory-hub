"""CLI for importing ChatGPT/Claude exports and managing shared_memory.db."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from shared_db import DEFAULT_DB_PATH, INDEX_DEFAULT_MAX_CHARS, INDEX_STALE_DAYS, SharedMemoryDB


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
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

    p_idx = sub.add_parser("index", help="MEMORY.md 목차 보기·다시 만들기·파일로 쓰기")
    p_idx.add_argument("--max-chars", type=int, default=INDEX_DEFAULT_MAX_CHARS, help="목차 글자 수 상한")
    p_idx.add_argument("--stale-days", type=int, default=INDEX_STALE_DAYS, help="이 날수 넘게 안 바뀐 기억은 '오래된 기억'으로")
    p_idx.add_argument("--rebuild", action="store_true", help="캐시를 무시하고 새로 만들기")
    p_idx.add_argument("--write", metavar="PATH", help="목차를 이 경로에 MEMORY.md로 쓰기 (BOM 없는 UTF-8)")
    p_idx.add_argument("--json", action="store_true", help="통계까지 JSON으로 출력")

    p_show = sub.add_parser("show", help="목차의 #번호로 기억 한 건 열기")
    p_show.add_argument("id", type=int)

    args = parser.parse_args()
    db = SharedMemoryDB(args.db)

    if args.cmd == "stats":
        print(json.dumps(db.get_stats(), ensure_ascii=False, indent=2))
    elif args.cmd == "import-chatgpt":
        data = json.loads(Path(args.json_file).read_text(encoding="utf-8-sig"))
        print(json.dumps(db.import_chatgpt_export(data), ensure_ascii=False, indent=2))
    elif args.cmd == "import-claude":
        data = json.loads(Path(args.json_file).read_text(encoding="utf-8-sig"))
        print(json.dumps(db.import_claude_export(data), ensure_ascii=False, indent=2))
    elif args.cmd == "remember":
        print(json.dumps(db.save_memory(args.summary, args.content, args.agent, args.category, args.importance, args.tags), ensure_ascii=False, indent=2))
    elif args.cmd == "search":
        print(json.dumps(db.search(args.query, source=args.source), ensure_ascii=False, indent=2))
    elif args.cmd == "index":
        opts = {"max_chars": args.max_chars, "stale_days": args.stale_days, "rebuild": args.rebuild}
        data = db.write_memory_index_file(args.write, **opts) if args.write else db.get_memory_index(**opts)
        if args.json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
        else:
            print(data["index"])
            if args.write:
                print(f"\n→ {args.write}에 썼습니다 ({data['chars']}자).")
    elif args.cmd == "show":
        mem = db.get_memory(args.id)
        if not mem:
            raise SystemExit(f"#{args.id} 기억이 없습니다.")
        print(json.dumps(mem, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
