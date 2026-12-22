"""Shared HTTP API, OpenAPI 3.1 schema (for ChatGPT Actions), and Web Dashboard."""

from __future__ import annotations

import hmac
import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from shared_db import DEFAULT_DB_PATH, INDEX_DEFAULT_MAX_CHARS, SharedMemoryDB

INDEX_MAX_CHARS = int(os.environ.get("SHARED_MEMORY_INDEX_MAX_CHARS", str(INDEX_DEFAULT_MAX_CHARS)))


def build_openapi_spec(server_url: str = "http://127.0.0.1:8000") -> dict[str, Any]:
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Shared AI Memory Hub (Gemini / ChatGPT / Claude)",
            "version": "1.1.0",
            "description": "Gemini, ChatGPT, Claude가 하나의 SQLite 장기기억과 대화 기록을 함께 공유하는 API",
        },
        "servers": [{"url": server_url}],
        "paths": {
            "/api/stats": {
                "get": {
                    "operationId": "getMemoryStats",
                    "summary": "공용 DB 통계 조회",
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/context": {
                "get": {
                    "operationId": "getSharedContext",
                    "summary": "질문과 관련된 공용 장기기억 컨텍스트 가져오기",
                    "parameters": [
                        {"name": "q", "in": "query", "schema": {"type": "string"}},
                        {"name": "limit", "in": "query", "schema": {"type": "integer", "default": 8}},
                        {"name": "include_index", "in": "query", "schema": {"type": "integer", "default": 1}, "description": "1이면 MEMORY.md 목차를 앞에 붙인다"},
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/index": {
                "get": {
                    "operationId": "getMemoryIndex",
                    "summary": "MEMORY.md 목차 조회 (대화 시작 때 먼저 읽기)",
                    "parameters": [
                        {"name": "max_chars", "in": "query", "schema": {"type": "integer", "default": INDEX_DEFAULT_MAX_CHARS}},
                        {"name": "rebuild", "in": "query", "schema": {"type": "integer", "default": 0}},
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/memories/{id}": {
                "get": {
                    "operationId": "getMemory",
                    "summary": "목차의 #번호로 기억 한 건 열기",
                    "parameters": [
                        {"name": "id", "in": "path", "required": True, "schema": {"type": "integer"}},
                    ],
                    "responses": {"200": {"description": "OK"}, "404": {"description": "Not found"}},
                }
            },
            "/api/search": {
                "get": {
                    "operationId": "searchSharedMemory",
                    "summary": "공용 대화 및 장기기억 통합 검색",
                    "parameters": [
                        {"name": "q", "in": "query", "required": True, "schema": {"type": "string"}},
                        {"name": "source", "in": "query", "schema": {"type": "string"}},
                        {"name": "limit", "in": "query", "schema": {"type": "integer", "default": 10}},
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/api/memories": {
                "post": {
                    "operationId": "saveSharedMemory",
                    "summary": "새 장기기억을 공용 SQLite DB에 저장",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["summary", "content"],
                                    "properties": {
                                        "summary": {"type": "string"},
                                        "content": {"type": "string"},
                                        "source_agent": {"type": "string", "default": "chatgpt"},
                                        "category": {"type": "string", "default": "general"},
                                        "importance": {"type": "integer", "default": 4},
                                        "tags": {"type": "string", "default": ""},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"201": {"description": "Created"}},
                }
            },
        },
    }


HTML_PAGE = r"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>공용 AI SQLite 메모리 허브 (Gemini · ChatGPT · Claude)</title>
<style>
  :root {
    --bg: #f4f6fb; --card: #fff; --text: #1e293b; --muted: #64748b;
    --border: #e2e8f0; --primary: #2563eb; --accent: #0f766e; --danger: #dc2626;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Malgun Gothic", "Noto Sans KR", sans-serif; background: var(--bg); color: var(--text); }
  header { background: #0f172a; color: #fff; padding: 14px 22px; display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
  header h1 { margin: 0; font-size: 17px; }
  .stats { font-size: 12.5px; color: #cbd5e1; }
  .stats b { color: #fff; }
  .filter-bar { max-width: 1320px; margin: 14px auto 0; padding: 0 16px; display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
  .chip { padding: 6px 12px; border-radius: 999px; border: 1px solid var(--border); background: #fff; color: var(--text); cursor: pointer; font-size: 12.5px; font-weight: 600; }
  .chip.active { background: #0f172a; color: #fff; border-color: #0f172a; }
  .container { max-width: 1320px; margin: 12px auto; padding: 0 16px 32px; display: grid; grid-template-columns: 300px 1fr 380px; gap: 14px; }
  @media (max-width: 1080px) { .container { grid-template-columns: 1fr; } }
  .card { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 14px; display: flex; flex-direction: column; gap: 10px; }
  .card h2 { margin: 0; font-size: 14.5px; display: flex; justify-content: space-between; align-items: center; }
  input, select, textarea { width: 100%; padding: 8px 10px; border: 1px solid var(--border); border-radius: 8px; font-size: 13px; font-family: inherit; }
  textarea { min-height: 66px; resize: vertical; }
  button { border: none; border-radius: 8px; padding: 7px 11px; font-size: 12.5px; font-weight: 600; cursor: pointer; background: var(--primary); color: #fff; }
  button.secondary { background: #e2e8f0; color: var(--text); }
  button.accent { background: var(--accent); }
  button.danger { background: #fee2e2; color: var(--danger); padding: 3px 7px; font-size: 11px; }
  .row { display: flex; gap: 6px; align-items: center; }
  .list { display: flex; flex-direction: column; gap: 8px; max-height: 450px; overflow-y: auto; }
  .item { border: 1px solid var(--border); border-radius: 8px; padding: 9px; cursor: pointer; }
  .item.active { border-color: var(--primary); background: #eff6ff; }
  .badge { display: inline-block; padding: 2px 7px; border-radius: 999px; font-size: 10.5px; font-weight: 700; text-transform: uppercase; }
  .b-gemini { background: #dbeafe; color: #1d4ed8; }
  .b-chatgpt { background: #dcfce7; color: #15803d; }
  .b-claude { background: #ffedd5; color: #c2410c; }
  .b-default { background: #e2e8f0; color: #334155; }
  .meta { font-size: 11px; color: var(--muted); }
  .msg-box { background: #f8fafc; border: 1px solid var(--border); border-radius: 8px; padding: 10px; max-height: 330px; overflow-y: auto; display: flex; flex-direction: column; gap: 7px; }
  .msg { padding: 8px 10px; border-radius: 8px; font-size: 12.5px; line-height: 1.5; white-space: pre-wrap; }
  .msg.user { background: #dbeafe; align-self: flex-end; max-width: 90%; }
  .msg.assistant { background: #fff; border: 1px solid var(--border); align-self: flex-start; max-width: 92%; }
  .pre-box { background: #0f172a; color: #e2e8f0; padding: 9px; border-radius: 8px; font-size: 12px; white-space: pre-wrap; max-height: 320px; overflow-y: auto; display: none; }
</style>
</head>
<body>
<header>
  <h1>공용 AI SQLite 메모리 허브 (Gemini · ChatGPT · Claude)</h1>
  <div class="stats" id="statsBar">불러오는 중...</div>
</header>

<div class="filter-bar">
  <span class="meta">AI 필터:</span>
  <button class="chip active" data-src="all" onclick="setSource('all')">전체</button>
  <button class="chip" data-src="gemini" onclick="setSource('gemini')">Gemini</button>
  <button class="chip" data-src="chatgpt" onclick="setSource('chatgpt')">ChatGPT</button>
  <button class="chip" data-src="claude" onclick="setSource('claude')">Claude</button>
  <span style="flex:1"></span>
  <a href="/openapi.json" target="_blank" class="chip" style="text-decoration:none;">OpenAPI 스펙 (ChatGPT용)</a>
  <button class="secondary" onclick="downloadExport()">JSON 백업</button>
  <button class="secondary" onclick="setKey()" id="keyBtn">API 키</button>
</div>

<div class="container">
  <section class="card">
    <h2>공용 대화 목록</h2>
    <div class="row">
      <select id="newSource" style="width:98px;">
        <option value="gemini">Gemini</option>
        <option value="chatgpt">ChatGPT</option>
        <option value="claude">Claude</option>
        <option value="manual">수동</option>
      </select>
      <input id="newTitle" placeholder="새 대화 제목..." />
      <button onclick="createConv()">추가</button>
    </div>
    <div class="list" id="convList"></div>
  </section>

  <section class="card">
    <h2>
      <span id="activeTitle">대화를 선택하세요</span>
      <button class="accent" onclick="promoteConv()">장기기억 승격</button>
    </h2>
    <div class="msg-box" id="msgList"></div>
    <div class="row">
      <select id="msgRole" style="width:105px;">
        <option value="user">user</option>
        <option value="assistant">assistant</option>
      </select>
      <input id="msgInput" placeholder="메시지 저장..." />
      <button onclick="addMsg()">저장</button>
    </div>
    <div class="row">
      <input id="searchQ" placeholder="전체 AI 통합 검색어..." />
      <button class="secondary" onclick="doSearch()">검색</button>
      <button class="secondary" onclick="loadCtx()">공용 컨텍스트</button>
    </div>
    <div class="row">
      <button class="secondary" onclick="loadIndex(false)">목차 (MEMORY.md)</button>
      <button class="secondary" onclick="loadIndex(true)">목차 다시 만들기</button>
    </div>
    <div class="pre-box" id="ctxBox"></div>
  </section>

  <section class="card">
    <h2>공용 장기기억 저장소</h2>
    <input id="memSummary" placeholder="요약 (예: 선호 코드 스타일)" />
    <textarea id="memContent" placeholder="Gemini·ChatGPT·Claude가 함께 기억할 내용..."></textarea>
    <div class="row">
      <select id="memAgent">
        <option value="shared">공용 (shared)</option>
        <option value="gemini">gemini</option>
        <option value="chatgpt">chatgpt</option>
        <option value="claude">claude</option>
      </select>
      <select id="memCat">
        <option value="fact">fact</option>
        <option value="preference">preference</option>
        <option value="project">project</option>
        <option value="decision">decision</option>
        <option value="general">general</option>
      </select>
      <select id="memImp" style="width:74px;">
        <option value="5">★5</option>
        <option value="4" selected>★4</option>
        <option value="3">★3</option>
      </select>
    </div>
    <div class="row">
      <input id="memTags" placeholder="태그 (쉼표 구분)" />
      <button class="accent" onclick="saveMem()">저장</button>
    </div>
    <div class="list" id="memList"></div>
  </section>
</div>

<script>
let currentSource = 'all';
let activeConvId = null;

function badge(src) {
  const s = (src || 'default').toLowerCase();
  const cls = ['gemini','chatgpt','claude'].includes(s) ? `b-${s}` : 'b-default';
  return `<span class="badge ${cls}">${esc(s)}</span>`;
}
function esc(s) {
  return String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
}
// SHARED_MEMORY_API_KEY를 설정한 서버는 모든 /api 요청에 Authorization 헤더가 필요하다.
// 키는 이 브라우저의 localStorage에만 저장되고, 'API 키' 버튼에서 지울 수 있다.
const KEY_STORE = 'sharedMemoryHubApiKey';
function authHeaders(extra={}) {
  const key = localStorage.getItem(KEY_STORE) || '';
  return key ? {...extra, 'Authorization': `Bearer ${key}`} : {...extra};
}
function setKey() {
  const cur = localStorage.getItem(KEY_STORE) || '';
  const v = prompt('API 키를 입력하세요 (비우면 저장된 키를 지웁니다):', cur ? '••••' : '');
  if (v === null || v === '••••') return false;
  if (v.trim()) localStorage.setItem(KEY_STORE, v.trim()); else localStorage.removeItem(KEY_STORE);
  return true;
}
async function rawFetch(url, opts={}) {
  const go = () => fetch(url, {...opts, headers: authHeaders({'Content-Type':'application/json', ...(opts.headers||{})})});
  let r = await go();
  if (r.status === 401 && setKey()) r = await go();
  return r;
}
async function api(url, opts={}) {
  const r = await rawFetch(url, opts);
  if (!r.ok) throw new Error((await r.json().catch(()=>({}))).error || r.statusText);
  return r.json();
}
async function downloadExport() {
  const r = await rawFetch('/api/export');
  if (!r.ok) { alert('백업을 받지 못했습니다: ' + r.status); return; }
  const blob = await r.blob();
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `shared_memory_backup_${new Date().toISOString().slice(0,10)}.json`;
  a.click();
  URL.revokeObjectURL(a.href);
}
async function loadIndex(rebuild) {
  const r = await api(`/api/index?rebuild=${rebuild ? 1 : 0}`);
  const b = document.getElementById('ctxBox');
  b.style.display = 'block';
  b.textContent = r.index + `\n\n(${r.chars}자 / 상한 ${r.max_chars}자 · 표시 ${r.shown} · 빠짐 ${r.omitted} · 중복 합침 ${r.duplicates_merged} · 오래됨 ${r.stale})`;
}
async function setSource(src) {
  currentSource = src;
  document.querySelectorAll('.chip[data-src]').forEach(b => b.classList.toggle('active', b.dataset.src === src));
  await Promise.all([loadConvs(), loadMems()]);
}
async function refreshStats() {
  const s = await api('/api/stats');
  document.getElementById('statsBar').innerHTML =
    `대화 <b>${s.conversations}</b> · 메시지 <b>${s.messages}</b> · 공용 기억 <b>${s.memories}</b> · DB ${(s.db_size_bytes/1024).toFixed(1)} KB`;
}
async function loadConvs() {
  const list = await api(`/api/conversations?source=${currentSource}`);
  const box = document.getElementById('convList');
  box.innerHTML = list.length ? '' : '<div class="meta">대화가 없습니다.</div>';
  if (list.length && !list.some(c => c.id === activeConvId)) activeConvId = list[0].id;
  for (const c of list) {
    const d = document.createElement('div');
    d.className = 'item' + (c.id === activeConvId ? ' active' : '');
    d.innerHTML = `<div style="font-weight:600;font-size:13px;">${badge(c.source)} ${esc(c.title)}</div><div class="meta">메시지 ${c.message_count}개 · ${c.updated_at.slice(0,16).replace('T',' ')}</div>`;
    d.onclick = () => selectConv(c.id);
    box.appendChild(d);
  }
  if (list.length) await selectConv(activeConvId);
}
async function selectConv(id) {
  activeConvId = id;
  const c = await api(`/api/conversations/${id}`);
  document.getElementById('activeTitle').innerHTML = `${badge(c.source)} ${esc(c.title)}`;
  const ml = document.getElementById('msgList');
  ml.innerHTML = c.messages.map(m => `<div class="msg ${m.role}"><div class="meta">${esc(m.role)} · ${esc(m.source)}</div>${esc(m.content)}</div>`).join('');
  ml.scrollTop = ml.scrollHeight;
}
async function createConv() {
  const title = document.getElementById('newTitle').value.trim();
  if (!title) return;
  const c = await api('/api/conversations', {method:'POST', body:JSON.stringify({title, source: document.getElementById('newSource').value})});
  document.getElementById('newTitle').value = '';
  activeConvId = c.id;
  await Promise.all([loadConvs(), refreshStats()]);
}
async function addMsg() {
  if (!activeConvId) return;
  const content = document.getElementById('msgInput').value.trim();
  if (!content) return;
  await api(`/api/conversations/${activeConvId}/messages`, {method:'POST', body:JSON.stringify({role: document.getElementById('msgRole').value, content})});
  document.getElementById('msgInput').value = '';
  await Promise.all([selectConv(activeConvId), refreshStats()]);
}
async function promoteConv() {
  if (!activeConvId) return;
  const summary = prompt('공용 장기기억 한 줄 요약:', '');
  if (summary === null) return;
  await api(`/api/conversations/${activeConvId}/promote`, {method:'POST', body:JSON.stringify({summary: summary || null, category:'project', importance:4})});
  await Promise.all([loadMems(), refreshStats()]);
}
async function loadMems(items=null) {
  const list = items || await api(`/api/memories?source=${currentSource}`);
  const box = document.getElementById('memList');
  box.innerHTML = list.length ? '' : '<div class="meta">장기기억이 없습니다.</div>';
  for (const m of list) {
    const d = document.createElement('div');
    d.className = 'item';
    d.style.cursor = 'default';
    d.innerHTML = `<div class="row" style="justify-content:space-between;"><span>${badge(m.source_agent)} <span class="meta">${esc(m.category)} · ★${m.importance}</span></span><button class="danger" onclick="delMem(${m.id})">삭제</button></div><div style="font-weight:600;font-size:12.5px;margin-top:4px;">${esc(m.summary)}</div><div style="font-size:12px;white-space:pre-wrap;">${esc(m.content)}</div>`;
    box.appendChild(d);
  }
}
async function saveMem() {
  const summary = document.getElementById('memSummary').value.trim();
  const content = document.getElementById('memContent').value.trim();
  if (!summary || !content) return;
  await api('/api/memories', {method:'POST', body:JSON.stringify({
    summary, content,
    source_agent: document.getElementById('memAgent').value,
    category: document.getElementById('memCat').value,
    importance: Number(document.getElementById('memImp').value),
    tags: document.getElementById('memTags').value.trim(),
  })});
  document.getElementById('memSummary').value = '';
  document.getElementById('memContent').value = '';
  document.getElementById('memTags').value = '';
  await Promise.all([loadMems(), refreshStats()]);
}
async function delMem(id) {
  await api(`/api/memories/${id}`, {method:'DELETE'});
  await Promise.all([loadMems(), refreshStats()]);
}
async function doSearch() {
  const q = document.getElementById('searchQ').value.trim();
  const r = await api(`/api/search?source=${currentSource}&q=${encodeURIComponent(q)}`);
  await loadMems(r.memories);
  const b = document.getElementById('ctxBox');
  b.style.display = 'block';
  b.textContent = `통합 검색: 기억 ${r.memories.length}건, 메시지 ${r.messages.length}건\n` +
    r.messages.slice(0,5).map(m => `- [${m.source}] ${m.conversation_title}: ${m.content}`).join('\n');
}
async function loadCtx() {
  const q = document.getElementById('searchQ').value.trim();
  const r = await api(`/api/context?limit=8&q=${encodeURIComponent(q)}`);
  const b = document.getElementById('ctxBox');
  b.style.display = 'block';
  b.textContent = r.context || '(일치하는 공용 장기기억이 없습니다.)';
}
Promise.all([refreshStats(), loadConvs(), loadMems()]).catch(e => {
  document.getElementById('statsBar').textContent = '불러오지 못했습니다: ' + e.message + ' (API 키를 확인하세요)';
});
</script>
</body>
</html>
"""


def make_handler(db: SharedMemoryDB, api_key: str | None = None):
    class SharedHTTPHandler(BaseHTTPRequestHandler):
        def _send_json(self, data: Any, status: int = 200) -> None:
            payload = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def _check_auth(self, path: str) -> bool:
            # "/"(대시보드 HTML)와 OpenAPI 스펙은 키 없이 열리고, 데이터는 모두 키가 필요하다.
            if not api_key or path in {"/", "/openapi.json"}:
                return True
            auth = self.headers.get("Authorization", "")
            return hmac.compare_digest(auth.encode("utf-8"), f"Bearer {api_key}".encode("utf-8"))

        def _read_json(self) -> Any:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            # utf-8-sig: PowerShell 5 등이 붙이는 BOM이 있어도 읽는다.
            return json.loads(raw.decode("utf-8-sig") or "{}")

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            print(f"[HTTP] {self.address_string()} - {format % args}")

        def do_OPTIONS(self) -> None:
            self._send_json({"ok": True})

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)
            if not self._check_auth(path):
                return self._send_json({"error": "Unauthorized"}, 401)
            try:
                if path == "/":
                    payload = HTML_PAGE.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                elif path == "/openapi.json":
                    host = self.headers.get("Host", "127.0.0.1:8000")
                    scheme = "https" if "https" in self.headers.get("X-Forwarded-Proto", "") else "http"
                    self._send_json(build_openapi_spec(f"{scheme}://{host}"))
                elif path == "/api/stats":
                    self._send_json(db.get_stats())
                elif path == "/api/conversations":
                    self._send_json(db.list_conversations(source=qs.get("source", ["all"])[0], limit=int(qs.get("limit", ["50"])[0])))
                elif m := re.fullmatch(r"/api/conversations/(\d+)", path):
                    conv = db.get_conversation(int(m.group(1)))
                    self._send_json(conv if conv else {"error": "Not found"}, 200 if conv else 404)
                elif path == "/api/index":
                    self._send_json(db.get_memory_index(
                        max_chars=int(qs.get("max_chars", [str(INDEX_MAX_CHARS)])[0]),
                        rebuild=qs.get("rebuild", ["0"])[0] in {"1", "true"},
                    ))
                elif path == "/MEMORY.md":
                    payload = (db.get_memory_index(max_chars=INDEX_MAX_CHARS)["index"] + "\n").encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/markdown; charset=utf-8")
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                elif m := re.fullmatch(r"/api/memories/(\d+)", path):
                    mem = db.get_memory(int(m.group(1)))
                    self._send_json(mem if mem else {"error": "Not found"}, 200 if mem else 404)
                elif path == "/api/memories":
                    self._send_json(db.list_memories(source_agent=qs.get("source", ["all"])[0], category=qs.get("category", [None])[0]))
                elif path == "/api/search":
                    self._send_json(db.search(qs.get("q", [""])[0], source=qs.get("source", ["all"])[0], limit=int(qs.get("limit", ["20"])[0])))
                elif path == "/api/context":
                    ctx = db.build_shared_context(
                        qs.get("q", [""])[0],
                        limit=int(qs.get("limit", ["8"])[0]),
                        include_index=qs.get("include_index", ["1"])[0] in {"1", "true"},
                        index_max_chars=INDEX_MAX_CHARS,
                    )
                    self._send_json({"context": ctx})
                elif path == "/api/export":
                    self._send_json(db.export_all())
                else:
                    self._send_json({"error": "Not found"}, 404)
            except Exception as exc:
                self._send_json({"error": str(exc)}, 500)

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            if not self._check_auth(path):
                return self._send_json({"error": "Unauthorized"}, 401)
            try:
                body = self._read_json()
                if path == "/api/conversations":
                    conv, created = db.create_or_get_conversation(
                        title=body.get("title", "새 대화"),
                        source=body.get("source", "manual"),
                        external_id=body.get("external_id"),
                    )
                    self._send_json(conv, 201 if created else 200)
                elif m := re.fullmatch(r"/api/conversations/(\d+)/messages", path):
                    msg = db.add_message(
                        int(m.group(1)),
                        body.get("role", "user"),
                        body.get("content", ""),
                        source=body.get("source", "manual"),
                    )
                    self._send_json(msg, 201)
                elif m := re.fullmatch(r"/api/conversations/(\d+)/promote", path):
                    mem = db.promote_conversation(
                        int(m.group(1)),
                        summary=body.get("summary"),
                        category=body.get("category", "project"),
                        importance=int(body.get("importance", 4)),
                        tags=body.get("tags", ""),
                    )
                    self._send_json(mem, 201)
                elif path == "/api/memories":
                    mem = db.save_memory(
                        summary=body["summary"],
                        content=body["content"],
                        source_agent=body.get("source_agent", "api"),
                        category=body.get("category", "general"),
                        importance=int(body.get("importance", 3)),
                        tags=body.get("tags", ""),
                    )
                    self._send_json(mem, 201)
                elif path == "/api/import/chatgpt":
                    self._send_json(db.import_chatgpt_export(body))
                elif path == "/api/import/claude":
                    self._send_json(db.import_claude_export(body))
                elif path == "/api/index/rebuild":
                    self._send_json(db.get_memory_index(
                        max_chars=int(body.get("max_chars", INDEX_MAX_CHARS)),
                        rebuild=True,
                    ))
                else:
                    self._send_json({"error": "Not found"}, 404)
            except Exception as exc:
                self._send_json({"error": str(exc)}, 400)

        def do_DELETE(self) -> None:
            parsed = urlparse(self.path)
            if not self._check_auth(parsed.path):
                return self._send_json({"error": "Unauthorized"}, 401)
            if m := re.fullmatch(r"/api/memories/(\d+)", parsed.path):
                ok = db.delete_memory(int(m.group(1)))
                self._send_json({"deleted": ok}, 200 if ok else 404)
            elif m := re.fullmatch(r"/api/conversations/(\d+)", parsed.path):
                ok = db.delete_conversation(int(m.group(1)))
                self._send_json({"deleted": ok}, 200 if ok else 404)
            else:
                self._send_json({"error": "Not found"}, 404)

    return SharedHTTPHandler


def main() -> None:
    host = os.environ.get("SHARED_MEMORY_HOST", "127.0.0.1")
    port = int(os.environ.get("SHARED_MEMORY_PORT", "8000"))
    db_path = os.environ.get("SHARED_MEMORY_DB_PATH", str(DEFAULT_DB_PATH))
    api_key = os.environ.get("SHARED_MEMORY_API_KEY") or None
    db = SharedMemoryDB(db_path)
    server = ThreadingHTTPServer((host, port), make_handler(db, api_key=api_key))
    print(f"공용 AI SQLite 메모리 허브 실행 중: http://{host}:{port}")
    print(f"OpenAPI 스펙 (ChatGPT Actions): http://{host}:{port}/openapi.json")
    print(f"DB 파일: {db.db_path}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n서버를 종료합니다.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
