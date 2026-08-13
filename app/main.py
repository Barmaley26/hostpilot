"""HostPilot web app — the host's autonomous inbox.

FastAPI wrapper around the ADK agent: guest inquiries arrive (demo form or
API), the agent handles them end-to-end, the host sees inquiries, agent
actions and the resulting bookings on one screen.
"""

from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime

from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from google.adk.runners import InMemoryRunner
from google.genai import types

from .agent import root_agent, _load

app = FastAPI(title="HostPilot")

_runner = InMemoryRunner(agent=root_agent)
_LOG_FILE = os.environ.get("HOSTPILOT_LOG", "/tmp/hostpilot_log.json")


def _log_load() -> list:
    try:
        with open(_LOG_FILE) as f:
            return json.load(f)
    except Exception:
        return []


def _log_save(items: list) -> None:
    with open(_LOG_FILE, "w") as f:
        json.dump(items, f, indent=2)


async def _handle_inquiry(text: str) -> dict:
    session = await _runner.session_service.create_session(
        app_name=_runner.app_name, user_id="host")
    actions: list[dict] = []
    reply = ""
    async for event in _runner.run_async(
            user_id="host", session_id=session.id,
            new_message=types.Content(role="user", parts=[types.Part(text=text)])):
        if event.content and event.content.parts:
            for p in event.content.parts:
                if p.function_call:
                    actions.append({"tool": p.function_call.name,
                                    "args": dict(p.function_call.args)})
                elif p.text:
                    reply = p.text
    entry = {
        "at": datetime.now().isoformat(timespec="seconds"),
        "inquiry": text,
        "actions": actions,
        "reply": reply,
    }
    log = _log_load()
    log.insert(0, entry)
    _log_save(log[:50])
    return entry


@app.post("/api/inquiry")
async def api_inquiry(request: Request):
    body = await request.json()
    text = (body.get("text") or "").strip()
    if not text:
        return JSONResponse({"error": "text required"}, status_code=400)
    entry = await _handle_inquiry(text)
    return entry


@app.get("/api/state")
async def api_state():
    return {"bookings": _load().get("bookings", []), "log": _log_load()}


@app.get("/healthz")
async def healthz():
    return {"ok": True}


@app.get("/", response_class=HTMLResponse)
async def index():
    return INDEX_HTML


INDEX_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>HostPilot — autonomous booking inbox</title>
<style>
:root{--bg:#f6f7fb;--card:#fff;--ink:#16181d;--mut:#6b7280;--acc:#2563eb;--ok:#059669}
*{box-sizing:border-box;margin:0}body{font:15px/1.5 system-ui,sans-serif;background:var(--bg);color:var(--ink)}
header{background:#fff;border-bottom:1px solid #e5e7eb;padding:14px 22px;display:flex;align-items:center;gap:10px}
header b{font-size:17px}header .tag{background:#eef2ff;color:#4338ca;font-size:11px;font-weight:700;
border-radius:99px;padding:3px 10px;text-transform:uppercase;letter-spacing:.04em}
main{max-width:1100px;margin:22px auto;padding:0 16px;display:grid;grid-template-columns:1fr 340px;gap:18px}
@media(max-width:840px){main{grid-template-columns:1fr}}
.card{background:var(--card);border:1px solid #e5e7eb;border-radius:14px;padding:18px}
h2{font-size:14px;text-transform:uppercase;letter-spacing:.05em;color:var(--mut);margin-bottom:12px}
textarea{width:100%;min-height:110px;border:1px solid #d1d5db;border-radius:10px;padding:12px;font:inherit;resize:vertical}
button{margin-top:10px;background:var(--acc);color:#fff;border:0;border-radius:10px;padding:11px 22px;
font-weight:600;cursor:pointer}button:disabled{background:#9ca3af}
.entry{border:1px solid #e5e7eb;border-radius:12px;padding:14px;margin-bottom:12px;background:#fff}
.entry .inq{color:#374151;font-style:italic;margin-bottom:8px;white-space:pre-wrap}
.act{font:12px/1.6 ui-monospace,monospace;background:#f3f4f6;border-radius:8px;padding:8px 10px;margin:6px 0;color:#334155}
.act b{color:#7c3aed}
.reply{white-space:pre-wrap;background:#f0fdf4;border:1px solid #bbf7d0;border-radius:10px;padding:12px;margin-top:8px}
.bk{display:flex;justify-content:space-between;border-bottom:1px solid #f3f4f6;padding:9px 2px;font-size:14px}
.bk:last-child{border:0}.bk .id{font-weight:700;color:var(--acc)}.bk .st{color:var(--ok);font-weight:600;font-size:12px}
.mut{color:var(--mut);font-size:13px}
.demo{font-size:12px;color:var(--mut);margin-top:8px}
.demo a{color:var(--acc);cursor:pointer;text-decoration:underline}
</style></head><body>
<header><b>⚡ HostPilot</b><span class="tag">autonomous inbox</span>
<span class="mut" style="margin-left:auto">Villa Palmera · Rawai, Phuket · powered by Gemini on Google Cloud</span></header>
<main>
<section>
  <div class="card">
    <h2>Incoming guest inquiry</h2>
    <textarea id="inq" placeholder="Paste a guest email or message — any language…"></textarea>
    <button id="go" onclick="send()">Let HostPilot handle it</button>
    <div class="demo">Try: <a onclick="fill(1)">Christmas family booking</a> ·
    <a onclick="fill(2)">dates unavailable</a> · <a onclick="fill(3)">Spanish inquiry</a> · <a onclick="fill(4)">Chinese inquiry</a></div>
  </div>
  <div id="feed" style="margin-top:16px"></div>
</section>
<aside>
  <div class="card"><h2>Calendar / bookings</h2><div id="bks" class="mut">No bookings yet.</div></div>
</aside>
</main>
<script>
const D=[null,
"Hi! We are a family of 6. We'd love to stay from December 20 to December 28 this year. Is the villa free for Christmas? If yes please book it. Sarah Mitchell, sarah.m@example.com",
"Hello, do you have availability December 22 to 27? We are 4 people. John, john@example.com",
"¡Hola! Nos gustaría alquilar la villa para Año Nuevo, del 29 de diciembre al 5 de enero, somos cuatro. Si está disponible, resérvenla por favor. Diego, diego@example.com",
"你好！我们想在圣诞节前租别墅，12月15日到19日，两位客人。如果有空请帮我们预订。谢谢！李伟, liwei@example.com"];
function fill(i){document.getElementById('inq').value=D[i]}
async function refresh(){
  const r=await fetch('/api/state');const s=await r.json();
  const bks=document.getElementById('bks');
  if(s.bookings.length){bks.innerHTML=s.bookings.map(b=>
    `<div class="bk"><span><span class="id">${b.id}</span> ${b.guest}<br>
     <span class="mut">${b.check_in} → ${b.check_out} · ${b.guests} guests · $${b.total_usd}</span></span>
     <span class="st">${b.status}</span></div>`).join('')}
  const feed=document.getElementById('feed');
  feed.innerHTML=s.log.map(e=>`<div class="entry">
    <div class="mut">${e.at}</div><div class="inq">${e.inquiry}</div>
    ${e.actions.map(a=>`<div class="act"><b>${a.tool}</b>(${JSON.stringify(a.args)})</div>`).join('')}
    <div class="reply">${e.reply}</div></div>`).join('');
}
async function send(){
  const t=document.getElementById('inq').value.trim();if(!t)return;
  const btn=document.getElementById('go');btn.disabled=true;btn.textContent='Agent working…';
  await fetch('/api/inquiry',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:t})});
  btn.disabled=false;btn.textContent='Let HostPilot handle it';
  document.getElementById('inq').value='';refresh();
}
refresh();setInterval(refresh,15000);
</script></body></html>"""
