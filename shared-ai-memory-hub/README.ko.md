# 공유 AI 메모리 허브 (Gemini · ChatGPT · Claude)

SQLite 파일 하나(WAL + FTS5)에 여러 AI가 함께 쓰는 장기기억과 대화 기록을 모은다.
파이썬 표준 라이브러리만 쓴다 (Python 3.10 이상).

| 파일 | 하는 일 |
|---|---|
| `shared_db.py` | 저장소. 기억·대화 저장, 검색, **목차(MEMORY.md) 생성** |
| `mcp_server.py` | Claude 등 MCP 클라이언트용 stdio 서버 |
| `server.py` | REST API + OpenAPI(ChatGPT Actions) + 웹 대시보드 |
| `cli.py` | 가져오기, 저장, 검색, 목차 |
| `setup_claude.ps1` | Claude Desktop 설정 (이제 BOM 없이 씀) |
| `tests/` | 시험 (`python -m unittest discover -s tests -v`): `test_hub.py` 기존 4개, `test_index.py` 새 24개 |
| `bench/compare.py` | 목차 주입 vs 검색 도구 비교 실험 |

## 1.1에서 바뀐 것

### 목차(MEMORY.md) 자동 생성
검색형 메모리는 AI가 검색을 해야만 쓰인다. 질문에 단서가 없으면(예: "함수 하나 짜 줘") AI는
'타입 힌트 필수' 같은 선호를 찾아볼 이유가 없다. 그래서 허브가 저장된 기억으로 짧은 목차를 만들고,
세션이 시작될 때 바로 넣어 준다.

```
# MEMORY.md (공용 장기기억 목차)
생성 2026-12-22T18:00:00+09:00 · 공용 기억 23건 · 목차에 21줄
세부 내용은 get_memory(#번호)로 열고, 목차에 없는 것은 search_memories로 찾으세요.

## preference (5건)
- #1 ★5 파이썬 코드는 타입 힌트 필수 (claude, 2026-12-22 · 같은 요약 #21)
...
## 오래된 기억 (90일 넘게 그대로, 2건)
- #17 ★3 작업 컴퓨터의 파이썬은 3.13 (gemini, 2026-06-05)
```

- 카테고리별로 한 줄 요약과 `#번호`(세부 위치)를 보여 준다.
- **중복**: 요약이 같은(대소문자·문장부호만 다른) 기억은 한 줄로 합치고 나머지 번호를 옆에 적는다.
- **오래된 기억**: 90일(`--stale-days`) 넘게 안 바뀐 기억은 따로 모으고 우선순위를 2점 내린다.
- **크기 상한**: 기본 3000자(`SHARED_MEMORY_INDEX_MAX_CHARS`). 넘치면 우선순위 낮은 줄부터 빼고
  몇 건이 빠졌는지 적는다. 우선순위 = 중요도 + 카테고리 가산(preference +1, decision·goal +0.5)
  − 오래됨 2 + 자주 열어 본 기억 최대 +1.
- **private 기억**은 목차에 넣지 않는다 (`agent`를 지정하면 그 에이전트의 것만 넣는다).
- 요약은 한 줄로 자르고 머리 기호(`#`, `-`, `>`)를 지워서, 저장된 문장이 목차 구조를 흉내 내지 못하게 한다.
- **캐시**: 기억이 추가·수정·삭제될 때만 트리거가 버전 숫자를 올리고, 목차는 버전이 바뀌었거나 날짜가
  바뀌었을 때만 다시 만든다. 조회 기록(열람 횟수)만 바뀐 경우에는 다시 만들지 않는다.
- 기존 검색(`search`, `search_memories`, `/api/search`)은 그대로다.

### 세션 시작 때 목차 받는 법
| 어디서 | 방법 |
|---|---|
| MCP | `initialize` 응답의 `instructions`에 목차가 들어간다 (지원하는 클라이언트는 시스템 프롬프트에 넣는다). 끄려면 `SHARED_MEMORY_INJECT_INDEX=0` |
| MCP | 리소스 `memory://index`, 한 건은 `memory://memories/{id}` |
| MCP 도구 | `get_shared_context`(목차 + 관련 기억, 기본값), `get_memory_index`, `get_memory` |
| REST | `GET /api/index`, `POST /api/index/rebuild`, `GET /MEMORY.md`, `GET /api/memories/{id}`, `GET /api/context`(기본으로 목차를 앞에 붙임, `include_index=0`으로 끔) |
| CLI | `python cli.py index`, `index --rebuild`, `index --write MEMORY.md`, `show 12` |

ChatGPT Actions라면 GPT 지침에 "대화 시작 때 getMemoryIndex를 먼저 호출"이라고 적어 둔다.
OpenAPI 스펙에 `getMemoryIndex`, `getMemory`가 추가됐다.

### 고친 문제
- **대시보드 401**: `SHARED_MEMORY_API_KEY`를 켜면 `/` 페이지는 열리지만 페이지 안의 fetch가
  `Authorization` 헤더를 안 보내서 모든 요청이 401이었다. 이제 401이 오면 키를 물어보고
  이 브라우저의 localStorage에 저장한 뒤 다시 보낸다. 상단 **API 키** 버튼으로 바꾸거나 지운다.
  JSON 백업도 헤더를 붙여 내려받는다.
- 키 비교를 `hmac.compare_digest`로 바꿨다.
- `connect()`가 연결을 닫지 않던 문제: `with self.connect()`가 끝나면 커밋하고 닫는다.
  (sqlite3의 기본 `with`는 닫지 않아서 Windows에서 DB 파일이 잠긴 채 남을 수 있었다.)
- MCP 서버가 Windows에서도 UTF-8로 주고받는다. 첫 줄의 BOM도 무시한다.
- 가져오기 JSON 파일과 REST 요청 본문에 BOM이 있어도 읽는다 (`utf-8-sig`).

## 설치와 실행

```bash
python cli.py stats                       # DB가 없으면 shared_memory.db를 만든다
python server.py                          # http://127.0.0.1:8000
python mcp_server.py                      # MCP 클라이언트가 실행한다
```

환경 변수: `SHARED_MEMORY_DB_PATH`, `SHARED_MEMORY_HOST`, `SHARED_MEMORY_PORT`,
`SHARED_MEMORY_API_KEY`, `SHARED_MEMORY_INDEX_MAX_CHARS`(기본 3000), `SHARED_MEMORY_INJECT_INDEX`(기본 1).

기존 DB는 그대로 쓸 수 있다. 처음 열 때 목차용 표(`hub_meta`, `memory_index_cache`)와 트리거가 추가된다.

### Claude Desktop 설정 예
```json
{
  "mcpServers": {
    "shared-memory": {
      "command": "python",
      "args": ["C:\\path\\to\\memory-hub\\mcp_server.py"],
      "env": { "SHARED_MEMORY_DB_PATH": "C:\\path\\to\\shared_memory.db" }
    }
  }
}
```

## Windows PowerShell 5에서 설정 파일 쓸 때 (BOM 주의)

Windows에 기본으로 깔린 **PowerShell 5.1**은 파일을 쓸 때 머리에 보이지 않는 표시(BOM)를 붙인다.

| 명령 (PowerShell 5.1) | 결과 |
|---|---|
| `Set-Content -Encoding UTF8`, `Out-File -Encoding utf8` | UTF-8 **+ BOM** |
| `>` / `>>` 리디렉션, 인코딩 없는 `Out-File` | **UTF-16 LE** + BOM |

BOM이 붙은 `claude_desktop_config.json` 같은 설정 파일은 프로그램에 따라 JSON 오류로 읽지 못하고,
MCP 서버가 아예 안 뜨기도 한다. 설정 파일은 이렇게 BOM 없이 쓴다.

```powershell
$json = @'
{ "mcpServers": { "shared-memory": { "command": "python", "args": ["C:\\path\\to\\memory-hub\\mcp_server.py"] } } }
'@
$path = "$env:APPDATA\Claude\claude_desktop_config.json"
[System.IO.File]::WriteAllText($path, $json, (New-Object System.Text.UTF8Encoding $false))
```

- 확인: `Format-Hex $path | Select-Object -First 1` 결과가 `EF BB BF`로 시작하면 BOM이 있다.
  `FF FE`로 시작하면 UTF-16이다.
- 이미 붙은 BOM 지우기:
  `[System.IO.File]::WriteAllText($path, [System.IO.File]::ReadAllText($path), (New-Object System.Text.UTF8Encoding $false))`
- PowerShell 7(`pwsh`)은 기본이 BOM 없는 UTF-8이다. `-Encoding utf8NoBOM`도 쓸 수 있다.
- 이 허브 자체는 BOM이 있어도 읽도록 고쳤다(가져오기 JSON, REST 본문, MCP 입력).
  하지만 다른 프로그램의 설정 파일은 그 프로그램이 읽으므로 위 방법으로 써야 한다.
- `python cli.py index --write MEMORY.md`는 BOM 없이 쓴다.

## 시험과 비교 실험

```bash
python -m unittest discover -s tests -v   # 28개. test_index.py 24개: 정상, 함정(중복·오래됨·상한·private·가짜 머리줄), 빈 DB, MCP, REST, 대시보드 fetch(node 있을 때)
python bench/compare.py                    # 목차 주입 vs 검색 도구, LLM 호출 없음 (결과 예: bench/results.txt)
python bench/compare.py --export-prompts prompts.jsonl   # 실제 LLM으로 돌릴 프롬프트 두 벌
```

비교 실험은 지어낸 기억 20건 + 함정(중복 3, 오래된 기억 2) + 잡다한 기억 0/200/1000건으로
"필요한 기억이 목차에 보이는가"와 "검색했을 때 상위 10개에 드는가"를 잰다.
모델이 실제로 검색을 할 확률은 잴 수 없어서 0.3/0.6/0.9로 놓고 계산만 한다. 실행하면 `bench/results.json`에 저장된다.

## 알려진 한계
- 목차에 실린 줄은 모든 에이전트의 프롬프트에 들어간다. 저장된 요약이 지시처럼 쓰여 있으면 모델이 따를 수 있다.
  머리 기호는 지우지만 문장 자체는 막지 못한다. 믿을 수 없는 내용은 저장하지 않거나 private로 둔다.
- 기존 검색은 바꾸지 않았다. 띄어 쓴 여러 낱말은 모두 들어 있어야(AND) 찾고, 물음표 같은 기호가 들어가면
  FTS가 오류를 내고 문장 전체로 LIKE 검색을 해서 자연스러운 질문으로는 거의 못 찾는다. 짧은 낱말로 검색해야 한다.
