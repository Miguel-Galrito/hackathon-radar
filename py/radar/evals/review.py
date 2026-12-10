"""Página local para rever o gold set: `radar-py review` → http://127.0.0.1:8765

Só escuta em 127.0.0.1 e só escreve em `dados/gold/gold.jsonl` (privado).
Cada item mostra o texto da fonte e os campos pré-preenchidos; ao guardar, o
servidor valida o esquema e as citações (têm de existir no texto) e marca o
item como revisto. Sem dependências: biblioteca padrão e um HTML inline.
"""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

from radar.enrich.source_text import SourceText
from radar.evals import gold


class Store:
    """O gold em memória, guardado no ficheiro a cada gravação."""

    def __init__(
        self,
        path: Path,
        texts: dict[str, SourceText],
        only: set[str] | None = None,
        fields: tuple[str, ...] | None = None,
    ):
        self.path = path
        self.texts = texts
        # `only`: os ids a mostrar (ex.: só o teste); `fields`: os campos do formulário
        # (modo rápido, D51). Os campos escondidos guardam-se como estavam.
        self.only = only
        self.fields = fields
        self.lock = threading.Lock()
        self.items = {f"{g.source}:{g.source_id}": g for g in gold.load(path)}

    def listing(self) -> list[dict]:
        out = []
        for gid, g in self.items.items():
            if self.only is not None and gid not in self.only:
                continue
            st = self.texts.get(gid)
            out.append(
                {
                    "id": gid,
                    "name": st.name if st else gid,
                    "source": g.source,
                    "reviewed": g.reviewed,
                    "stale": st is None or st.content_hash != g.content_hash,
                    "flags": len(g.problems),
                    "star": any(p.startswith("★") for p in g.problems),
                }
            )
        # Por rever primeiro; depois os ★ (a fila do Miguel), depois os com mais notas.
        return sorted(out, key=lambda i: (i["reviewed"], not i["star"], -i["flags"], i["id"]))

    def get(self, gid: str) -> dict | None:
        g = self.items.get(gid)
        if g is None:
            return None
        st = self.texts.get(gid)
        return {
            "id": gid,
            "name": st.name if st else gid,
            "text": st.text if st else "",
            "labels": g.labels,
            "reviewed": g.reviewed,
            "notes": g.notes,
            "problems": g.problems,
        }

    def save(self, gid: str, labels: dict, notes: str) -> list[str]:
        st = self.texts.get(gid)
        if gid not in self.items or st is None:
            return ["item desconhecido ou sem texto na base"]
        # O formulário só mostra parte dos campos (não tem prizes, sponsors nem format):
        # junta-se ao que o gold já tem, para gravar não apagar o resto (D50).
        labels = {**self.items[gid].labels, **labels}
        problems = gold.check(labels, st.text)
        if problems:
            return problems
        with self.lock:
            g = self.items[gid]
            g.labels = gold.Extraction.model_validate(labels).model_dump()
            g.notes = notes
            g.reviewed = True
            g.reviewed_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            g.content_hash = st.content_hash
            g.problems = []
            gold.save(self.path, list(self.items.values()))
        return []


def make_handler(store: Store):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):  # silencioso
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj: object) -> None:
            self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json")

        def do_GET(self):  # noqa: N802
            if self.path == "/":
                page = PAGE.replace("const ONLY=null;", f"const ONLY={json.dumps(store.fields)};")
                self._send(200, page.encode(), "text/html; charset=utf-8")
            elif self.path == "/api/items":
                self._json(200, store.listing())
            elif self.path.startswith("/api/items/"):
                item = store.get(unquote(self.path.removeprefix("/api/items/")))
                self._json(200 if item else 404, item or {"error": "não existe"})
            else:
                self._json(404, {"error": "não existe"})

        def do_POST(self):  # noqa: N802
            if not self.path.startswith("/api/items/"):
                self._json(404, {"error": "não existe"})
                return
            n = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except json.JSONDecodeError:
                self._json(400, {"problems": ["JSON inválido"]})
                return
            gid = unquote(self.path.removeprefix("/api/items/"))
            problems = store.save(gid, body.get("labels") or {}, str(body.get("notes") or ""))
            self._json(400 if problems else 200, {"problems": problems})

    return Handler


class ExclusiveServer(ThreadingHTTPServer):
    """Sem SO_REUSEADDR: no Windows, essa opção deixa dois servidores escutar na mesma
    porta sem erro, e o pedido ia parar ao antigo (visto a 9 dez). Assim, um segundo
    `radar-py review` falha logo com "porta ocupada"."""

    allow_reuse_address = False


def serve(store: Store, port: int = 8765) -> None:
    srv = ExclusiveServer(("127.0.0.1", port), make_handler(store))
    print(f"revisão do gold em http://127.0.0.1:{port} (Ctrl+C para parar)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


PAGE = r"""<!DOCTYPE html>
<html lang="pt-PT"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Revisão do gold</title>
<style>
:root{--bg:#fbfaf8;--fg:#1f1d1a;--muted:#6b665e;--line:#e6e2dc;--ok:#1d7a46;--bad:#b3261e;
--mark:#fff1a8;--accent:#1f3b66}
@media (prefers-color-scheme:dark){:root{--bg:#161514;--fg:#ece8e2;--muted:#a19b92;
--line:#2c2a27;--ok:#5fd08f;--bad:#ff8a80;--mark:#5c4d00;--accent:#8fb3ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);
font:14px/1.45 system-ui,"Segoe UI",sans-serif;display:grid;
grid-template-columns:220px minmax(0,1fr) minmax(340px,38%);height:100vh}
@media (max-width:900px){body{grid-template-columns:1fr;height:auto}nav{max-height:30vh}}
nav{border-right:1px solid var(--line);overflow:auto}nav h1{font-size:14px;margin:12px}
nav a{display:block;padding:6px 12px;color:var(--fg);text-decoration:none;
border-left:3px solid transparent;font-size:13px}
nav a.on{background:var(--line);border-left-color:var(--accent)}
nav a .s{color:var(--muted);font-size:11px}nav a.done::before{content:"✓ ";color:var(--ok)}
#text{overflow:auto;padding:16px 20px;white-space:pre-wrap}#text h2{margin:0 0 8px;font-size:18px}
mark{background:var(--mark);color:inherit}
form{border-left:1px solid var(--line);overflow:auto;padding:12px 16px}
fieldset{border:1px solid var(--line);border-radius:6px;margin:0 0 10px;padding:8px 10px}
legend{font-weight:600;font-size:12px;text-transform:uppercase;letter-spacing:.04em}
label{display:flex;gap:8px;align-items:center;margin:3px 0;font-size:13px}
label span{width:120px;color:var(--muted)}
input,select,textarea{flex:1;font:inherit;padding:3px 6px;border:1px solid var(--line);
border-radius:4px;background:var(--bg);color:var(--fg)}
textarea{width:100%;min-height:40px}.q.ok{border-color:var(--ok)}.q.bad{border-color:var(--bad)}
button{font:inherit;padding:8px 14px;border-radius:6px;border:0;background:var(--accent);
color:#fff;cursor:pointer}#msg{margin:8px 0;font-size:13px}#msg.bad{color:var(--bad)}
#msg.ok{color:var(--ok)}.hint{color:var(--muted);font-size:12px}
.warn{color:var(--bad);margin:4px 0}
</style></head><body>
<nav><h1 id="count">Gold</h1><div id="list"></div></nav>
<div id="text"></div>
<form id="f" onsubmit="return save(event)"></form>
<script>
const SPEC={
 is_hackathon:[["value","bool"],["kind","enum:hackathon,competition,meetup,workshop,course,conference,other"]],
 eligibility:[["students_ok","bool"],["open_to_portugal","bool"],["min_age","int"],
  ["partners_only","bool"],["restricted_to","str"]],
 team:[["min","int"],["max","int"]],platform:[["required","str"]],
 trains_models:[["value","bool"]],travel:[["value","bool"]],
 how_it_works:[["summary","text"]],hours:[["value","int"]]};
const ONLY=null;
let items=[],cur=null,text="";
const norm=s=>(s||"").replace(/[‘’]/g,"'").replace(/[“”]/g,'"')
 .replace(/[–—]/g,"-").replace(/\s+/g," ").trim().toLowerCase();
const esc=s=>s.replace(/[&<>]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;"}[c]));
async function load(){items=await (await fetch("/api/items")).json();renderList();
 const next=items.find(i=>!i.reviewed)||items[0];if(next)open(next.id)}
function renderList(){const d=items.filter(i=>i.reviewed).length;
 document.getElementById("count").textContent=`Gold: ${d} de ${items.length} revistos`;
 document.getElementById("list").innerHTML=items.map(i=>`<a href="#" data-id="${i.id}"
 class="${i.reviewed?"done":""} ${cur&&cur.id==i.id?"on":""}" onclick="open('${i.id}');return false">
 ${esc(i.name)}<br><span class="s">${i.source}${i.flags?` · ${i.flags} a ver`:""}${i.stale?" · bruto mudou":""}</span></a>`).join("")}
async function open(id){cur=await (await fetch("/api/items/"+encodeURIComponent(id))).json();
 text=cur.text;renderList();renderForm();highlight()}
function input(f,k,t,v){const val=v==null?"":v;
 if(t=="bool")return `<select name="${f}.${k}"><option value="">null</option>
  <option ${v===true?"selected":""}>true</option><option ${v===false?"selected":""}>false</option></select>`;
 if(t.startsWith("enum:"))return `<select name="${f}.${k}"><option value="">null</option>`+
  t.slice(5).split(",").map(o=>`<option ${v==o?"selected":""}>${o}</option>`).join("")+`</select>`;
 if(t=="text")return `<textarea name="${f}.${k}">${esc(String(val))}</textarea>`;
 return `<input name="${f}.${k}" value="${esc(String(val))}" ${t=="int"?'inputmode="numeric"':""}>`}
function renderForm(){const L=cur.labels;let h=`<div class="hint">${cur.reviewed?"Revisto.":"Por rever."}
 A citação tem de existir à letra no texto (fica verde).</div>`+
 (cur.problems||[]).map(x=>`<div class="hint warn">Nota: ${esc(x)}</div>`).join("");
 for(const f in SPEC){const v=L[f]||{};h+=`<fieldset${ONLY&&!ONLY.includes(f)?' hidden':''}><legend>${f}</legend>`;
  for(const [k,t] of SPEC[f])h+=`<label><span>${k}</span>${input(f,k,t,v[k])}</label>`;
  h+=`<label><span>quote</span><textarea class="q" name="${f}.quote">${esc(v.quote||"")}</textarea></label></fieldset>`}
 h+=`<label><span>notas</span><input name="notes" value="${esc(cur.notes||"")}"></label>
 <div id="msg"></div><button>Guardar e marcar revisto (Ctrl+Enter)</button>`;
 const F=document.getElementById("f");F.innerHTML=h;F.querySelectorAll(".q").forEach(q=>{
  q.oninput=()=>{checkQ(q);highlight()};checkQ(q)})}
function checkQ(q){const v=norm(q.value).replace(/^[ .…"']+|[ .…"']+$/g,"");
 q.className="q "+(!v?"":norm(text).includes(v)?"ok":"bad")}
function highlight(){let h=esc(text);document.querySelectorAll(".q").forEach(q=>{const v=q.value.trim();
 if(v.length>=3){const i=h.indexOf(esc(v));if(i>=0)h=h.slice(0,i)+"<mark>"+h.slice(i,i+esc(v).length)+
 "</mark>"+h.slice(i+esc(v).length)}});
 document.getElementById("text").innerHTML=`<h2>${esc(cur.name)}</h2>`+h}
function collect(){const L={};for(const f in SPEC){L[f]={};for(const [k,t] of SPEC[f]){
 const el=document.querySelector(`[name="${f}.${k}"]`);let v=el.value.trim();
 L[f][k]=v===""?null:t=="bool"?v=="true":t=="int"?parseInt(v,10):v}
 const q=document.querySelector(`[name="${f}.quote"]`).value.trim();L[f].quote=q||null}return L}
async function save(e){e&&e.preventDefault();const r=await fetch("/api/items/"+encodeURIComponent(cur.id),
 {method:"POST",headers:{"Content-Type":"application/json"},
  body:JSON.stringify({labels:collect(),notes:document.querySelector('[name=notes]').value})});
 const j=await r.json(),m=document.getElementById("msg");
 if(r.ok){m.className="ok";m.textContent="Guardado.";const it=items.find(i=>i.id==cur.id);it.reviewed=true;
  const next=items.find(i=>!i.reviewed);next?open(next.id):renderList()}
 else{m.className="bad";m.textContent=j.problems.join(" · ")}return false}
document.addEventListener("keydown",e=>{if(e.ctrlKey&&e.key=="Enter")save()});
load();
</script></body></html>
"""
