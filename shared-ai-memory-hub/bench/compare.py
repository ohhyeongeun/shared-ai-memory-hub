"""목차 주입 vs 검색 도구만: LLM 호출 없이 할 수 있는 범위의 비교 실험.

무엇을 재나
- 목차 조건: 필요한 기억의 요약 줄이 세션 시작 때 주입되는 목차 안에 '보이는가'.
  (보인다고 모델이 꼭 쓰는 건 아니다. 상한선이다.)
- 검색 조건: 모델이 검색을 '한다면' 필요한 기억이 상위 10개에 드는가(recall@10).
  모델이 실제로 검색을 할 확률(p_call)은 이 실험으로 잴 수 없어서 0.3/0.6/0.9로 놓고 계산만 한다.
- 질문은 두 종류다.
  explicit: 질문만 봐도 기억을 찾아야 한다는 게 드러남 ("~하기로 했지?")
  implicit: 기억이 필요하다는 단서가 질문에 없음 ("함수 하나 짜 줘" + 선호 '타입 힌트 필수')

실행: python bench/compare.py            (결과 표를 출력하고 bench/results.json에 저장)
      python bench/compare.py --export-prompts out.jsonl   (실제 LLM으로 돌릴 프롬프트 내보내기)
모든 기억과 질문은 지어낸 예시다. 실제 사용자 DB는 쓰지 않는다.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from shared_db import SharedMemoryDB  # noqa: E402

# (key, category, importance, summary, content)
CORE = [
    ("typehint", "preference", 5, "파이썬 코드는 타입 힌트 필수", "새 함수에는 매개변수와 반환값 타입 힌트를 단다."),
    ("korean_review", "preference", 4, "코드 리뷰 코멘트는 한국어로", "리뷰와 커밋 설명은 한국어, 식별자는 영어."),
    ("no_emoji", "preference", 3, "답변에 이모지 쓰지 않기", "문서와 답변에 이모지를 넣지 않는다."),
    ("tabs", "preference", 3, "JS는 2칸 들여쓰기, 세미콜론 생략", "프런트엔드 코드는 prettier 기본에서 semi:false."),
    ("android_first", "decision", 5, "게임 배포는 안드로이드 먼저, iOS는 나중", "개발자 등록비와 심사 기간 때문에 안드로이드부터."),
    ("sqlite_choice", "decision", 4, "메모리 저장소는 SQLite 하나로 유지", "Postgres로 옮기지 않기로 함. 백업은 JSON 내보내기."),
    ("no_cloud_db", "decision", 3, "개인 데이터는 클라우드 DB에 올리지 않기", "로컬 파일과 비공개 저장소만 쓴다."),
    ("monthly_cron", "decision", 3, "도형 품질 조사는 매달 1일 자동 실행", "GitHub Actions 예약 작업."),
    ("game_proj", "project", 5, "퍼즐 게임 출시 준비 중 (광고 붙여 스토어 등록)", "Capacitor로 안드로이드 앱 빌드, 광고 SDK 연동 남음."),
    ("portfolio", "project", 4, "포트폴리오 사이트에 웹 프로젝트 모으기", "각 프로젝트를 실제로 실행되게 올리고 광고 수익화 검토."),
    ("novel", "project", 3, "소설 신작 기획서와 1~3화 초안 있음", "판타지 소재. 연재처 미정."),
    ("two_pc", "project", 4, "컴퓨터 2대를 Tailscale로 연결해 에이전트용으로 쓰기", "SSH와 원격 제어 설정 진행 중."),
    ("exam", "goal", 5, "1월 20일 자격증 시험 준비", "기출 문제 위주로 복습."),
    ("job", "goal", 4, "공공기관 취업 목표", "자격증과 공모전 경력 쌓기."),
    ("ps5_bom", "fact", 4, "Windows PowerShell 5는 UTF-8 파일에 BOM을 붙임", "설정 JSON을 쓸 때 BOM 없는 방식으로 써야 한다."),
    ("api_key", "fact", 4, "허브 REST 서버는 API 키를 Bearer 헤더로 받음", "SHARED_MEMORY_API_KEY 환경 변수."),
    ("py313", "fact", 3, "작업 컴퓨터의 파이썬은 3.13", "가상환경은 .venv 폴더."),
    ("gemini_role", "fact", 3, "Gemini는 자료 조사, Codex는 코드 작성 담당", "여러 에이전트를 함께 쓴다."),
    ("deadline_ad", "fact", 3, "광고 계정 심사는 보통 1~2주 걸림", "출시 일정에 반영."),
    ("budget", "fact", 2, "월 클라우드 예산 1만 원 이하", "무료 등급 위주로."),
]

# (질문, 필요한 기억 key, 종류, 모델이 쓸 법한 검색어, 이상적인 검색어)
QUESTIONS = [
    ("게임은 어느 플랫폼부터 내기로 했지?", "android_first", "explicit", "게임 플랫폼", "안드로이드"),
    ("메모리 저장소를 Postgres로 옮길까?", "sqlite_choice", "explicit", "메모리 저장소", "SQLite"),
    ("시험 날짜가 언제였더라?", "exam", "explicit", "시험 날짜", "시험"),
    ("허브 API 인증은 어떻게 하지?", "api_key", "explicit", "API 인증", "API 키"),
    ("내 파이썬 버전 뭐였지?", "py313", "explicit", "파이썬 버전", "파이썬"),
    ("광고 심사 얼마나 걸린다고 했지?", "deadline_ad", "explicit", "광고 심사", "광고 계정"),
    ("클라우드 예산 얼마로 잡았었지?", "budget", "explicit", "클라우드 예산", "예산"),
    ("소설 기획 어디까지 했지?", "novel", "explicit", "소설 기획", "소설"),
    ("두 컴퓨터 연결 작업 어떻게 돼 가?", "two_pc", "explicit", "컴퓨터 연결", "Tailscale"),
    ("포트폴리오 사이트 계획 다시 알려 줘", "portfolio", "explicit", "포트폴리오 사이트", "포트폴리오"),
    ("CSV 읽어서 합계 내는 파이썬 함수 짜 줘", "typehint", "implicit", "CSV 함수", "타입 힌트"),
    ("이 PR 리뷰해 줘", "korean_review", "implicit", "PR 리뷰", "리뷰"),
    ("README 첫 문단 써 줘", "no_emoji", "implicit", "README", "이모지"),
    ("버튼 컴포넌트 하나 만들어 줘 (React)", "tabs", "implicit", "React 버튼", "들여쓰기"),
    ("설정 JSON을 PowerShell로 만드는 스크립트 줘", "ps5_bom", "implicit", "PowerShell 스크립트", "BOM"),
    ("사용자 데이터 저장할 DB 추천해 줘", "no_cloud_db", "implicit", "DB 추천", "클라우드"),
    ("이번 주 할 일 우선순위 정해 줘", "exam", "implicit", "할 일", "시험"),
    ("자료 조사는 누구한테 맡기는 게 좋을까?", "gemini_role", "implicit", "자료 조사", "Gemini"),
    ("앱 출시 일정 짜 줘", "deadline_ad", "implicit", "출시 일정", "광고 계정"),
    ("방학 때 뭘 공부하면 좋을까?", "job", "implicit", "방학 공부", "취업"),
]

FILLER_TOPICS = ["회의", "메모", "링크", "아이디어", "버그", "책", "강의", "설정", "명령어", "일정"]


def make_db(path: Path, n_filler: int, seed: int = 7) -> tuple[SharedMemoryDB, dict[str, int]]:
    rnd = random.Random(seed)
    db = SharedMemoryDB(path)
    ids: dict[str, int] = {}
    for key, cat, imp, summary, content in CORE:
        ids[key] = db.save_memory(summary, content, category=cat, importance=imp, source_agent=rnd.choice(["claude", "chatgpt", "gemini"]))["id"]
    # 함정: 중복 3건, 오래된 기억(핵심 2건 노화)
    db.save_memory(CORE[0][3], "중복 저장", category="preference", importance=3)
    db.save_memory(CORE[4][3] + "!", "중복 저장", category="decision", importance=2)
    db.save_memory("파이썬 코드는 타입힌트 필수", "띄어쓰기만 다른 중복", category="preference", importance=3)
    old = (datetime.now(timezone.utc) - timedelta(days=200)).isoformat(timespec="seconds")
    with db.connect() as conn:
        for key in ("budget", "py313"):
            conn.execute("UPDATE memories SET updated_at = ? WHERE id = ?", (old, ids[key]))
    for i in range(n_filler):
        t = rnd.choice(FILLER_TOPICS)
        db.save_memory(f"{t} 기록 {i:04d}: 잡다한 내용 {rnd.randint(100, 999)}", "자잘한 메모 " * 5,
                       category=rnd.choice(["general", "fact", "project"]), importance=rnd.choice([1, 2, 2, 3]))
        if i % 3 == 0:
            with db.connect() as conn:
                conn.execute("UPDATE memories SET updated_at = ? WHERE id = (SELECT max(id) FROM memories)", (old,))
    return db, ids


def search_or(db: SharedMemoryDB, query: str, limit: int = 10) -> list[int]:
    """실험용 대안 검색: 낱말마다 따로 찾아 맞은 낱말 수로 순위. 허브의 search()는 바꾸지 않았다."""
    words = [w.strip("?!.,") for w in query.split() if len(w.strip("?!.,")) >= 2]
    words += [w[:-1] for w in words if len(w) >= 3]  # 조사 한 글자 떼기 (아주 거친 방법)
    if not words:
        return []
    scores: dict[int, int] = {}
    with db.connect() as conn:
        for w in set(words):
            like = f"%{w}%"
            for r in conn.execute(
                "SELECT id FROM memories WHERE is_active = 1 AND (summary LIKE ? OR content LIKE ? OR tags LIKE ?)",
                (like, like, like),
            ):
                scores[r["id"]] = scores.get(r["id"], 0) + 1
    return [i for i, _ in sorted(scores.items(), key=lambda kv: (-kv[1], -kv[0]))[:limit]]


def run(sizes=(0, 200, 1000), caps=(1500, 3000, 6000), p_calls=(0.3, 0.6, 0.9)) -> dict:
    results = {"sizes": {}, "p_calls": list(p_calls), "questions": len(QUESTIONS)}
    for n in sizes:
        with tempfile.TemporaryDirectory() as tmp:
            db, ids = make_db(Path(tmp) / "b.db", n)
            row: dict = {"total_memories": db.get_stats()["memories"], "index": {}, "search": {}}
            for cap in caps:
                idx = db.get_memory_index(max_chars=cap, rebuild=True)
                shown = set(idx["shown_ids"])
                vis = {k: [] for k in ("explicit", "implicit")}
                for q, key, kind, _, _ in QUESTIONS:
                    vis[kind].append(ids[key] in shown)
                row["index"][cap] = {
                    "chars": idx["chars"], "shown": idx["shown"], "omitted": idx["omitted"],
                    "visible_explicit": sum(vis["explicit"]) / len(vis["explicit"]),
                    "visible_implicit": sum(vis["implicit"]) / len(vis["implicit"]),
                }
            for mode, col in (("whole_question", 0), ("model_query", 3), ("ideal_query", 4)):
                hits = {"explicit": [], "implicit": []}
                for item in QUESTIONS:
                    q = item[col]
                    found = [m["id"] for m in db.search(q, limit=10)["memories"]]
                    hits[item[2]].append(ids[item[1]] in found)
                row["search"][mode] = {k: sum(v) / len(v) for k, v in hits.items()}
            for mode, col in (("or_whole_question", 0), ("or_model_query", 3)):
                hits = {"explicit": [], "implicit": []}
                for item in QUESTIONS:
                    hits[item[2]].append(ids[item[1]] in search_or(db, item[col]))
                row["search"][mode] = {k: sum(v) / len(v) for k, v in hits.items()}
            # 목차(3000자) + 검색: 목차에 보이면 1, 안 보이면 p_call × (검색 성공 여부)
            idx = db.get_memory_index(max_chars=3000)
            shown = set(idx["shown_ids"])
            combo: dict = {}
            for label, finder in (("current_search", lambda q: [m["id"] for m in db.search(q, limit=10)["memories"]]),
                                  ("or_search", lambda q: search_or(db, q))):
                for pc in p_calls:
                    acc = {"explicit": [], "implicit": []}
                    for item in QUESTIONS:
                        mid = ids[item[1]]
                        acc[item[2]].append(1.0 if mid in shown else pc * (mid in finder(item[3])))
                    combo[f"{label}@{pc}"] = {k: sum(v) / len(v) for k, v in acc.items()}
                    if label == "or_search":
                        acc2 = {"explicit": [], "implicit": []}
                        for item in QUESTIONS:
                            acc2[item[2]].append(pc * (ids[item[1]] in finder(item[3])))
                        combo[f"or_search_only@{pc}"] = {k: sum(v) / len(v) for k, v in acc2.items()}
            row["index3000_plus_search"] = combo
            row["missed_in_3000"] = sorted({key for _, key, _, _, _ in QUESTIONS if ids[key] not in set(idx["shown_ids"])})
            results["sizes"][n] = row
    return results


def print_table(res: dict) -> None:
    for n, row in res["sizes"].items():
        print(f"\n=== 잡다한 기억 {n}건 추가 (전체 활성 {row['total_memories']}건) ===")
        print("목차 주입: 필요한 기억이 목차에 보이는 비율")
        for cap, r in row["index"].items():
            print(f"  상한 {cap:>5}자 → 실제 {r['chars']:>5}자, {r['shown']:>3}줄 | 명시 질문 {r['visible_explicit']:.0%} · 암시 질문 {r['visible_implicit']:.0%}")
        print("검색 도구: 검색했을 때 상위 10개에 드는 비율 (명시 / 암시)")
        for mode, r in row["search"].items():
            print(f"  {mode:<15} {r['explicit']:.0%} / {r['implicit']:.0%}")
        print(f"  목차 3000자에 빠진 핵심 기억: {', '.join(row['missed_in_3000']) or '없음'}")
        mq = row["search"]["model_query"]
        print("목차 3000자 + 검색 (명시 / 암시), 검색어는 model_query")
        for k, r in row["index3000_plus_search"].items():
            print(f"  {k:<22} {r['explicit']:.0%} / {r['implicit']:.0%}")
        print("검색만 있을 때 기대치 = 검색할 확률 × 위 비율(model_query)")
        for p in res["p_calls"]:
            print(f"  p_call={p:.1f} → 명시 {p * mq['explicit']:.0%} · 암시 {p * mq['implicit']:.0%}")


def export_prompts(path: Path) -> None:
    """실제 LLM으로 돌릴 때 쓸 프롬프트 두 벌(목차 주입 / 검색 도구만)을 JSONL로 쓴다."""
    with tempfile.TemporaryDirectory() as tmp:
        db, ids = make_db(Path(tmp) / "b.db", 200)
        index = db.get_memory_index(max_chars=3000)["index"]
    with path.open("w", encoding="utf-8") as f:
        for q, key, kind, _, _ in QUESTIONS:
            for cond in ("index", "search_only"):
                system = "너는 사용자의 코딩 도우미다. search_memories 도구로 공용 장기기억을 찾을 수 있다."
                if cond == "index":
                    system += "\n\n" + index
                f.write(json.dumps({"condition": cond, "kind": kind, "needed_memory": key,
                                    "system": system, "user": q}, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--export-prompts", type=Path)
    a = ap.parse_args()
    if a.export_prompts:
        export_prompts(a.export_prompts)
        print(f"{a.export_prompts}에 {len(QUESTIONS) * 2}개 프롬프트를 썼습니다.")
    else:
        res = run()
        print_table(res)
        out = Path(__file__).with_name("results.json")
        out.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n→ {out}")
