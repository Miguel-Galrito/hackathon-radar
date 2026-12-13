"""Página estática para o GitHub Pages: só factos, com link e atribuição.

Regras (docs/TERMOS.md):
- só entram as fontes de `PUBLISHABLE` (publicar = permitido ou cinzento a
  favor). É uma allowlist: uma fonte nova fica de fora até ser acrescentada
  aqui, depois de lidos os termos. MLH, Zindi, Topcoder e as páginas vigiadas
  (HackUPC, NASA) não entram sem autorização;
- só factos: nome, datas, formato e local, prémio, prazo e link para a página
  original. Nada de descrições, logótipos ou imagens;
- as fontes que pedem crédito (Hack Club, hackathonmaxxing) e os agregadores
  (dev.events) levam-no em cada linha e no rodapé;
- o ranking usa o perfil genérico (perfil.example.yaml), sem dados pessoais.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from html import escape
from pathlib import Path

from radar.rank import OPEN_STATUSES, Ranked
from radar.text import LISBON, fmt_day, fmt_span, local_day, parse_when


@dataclass(frozen=True)
class Attribution:
    label: str  # nome da fonte na página
    credit: str | None = None  # texto do crédito pedido pela fonte
    credit_url: str | None = None


PUBLISHABLE: dict[str, Attribution] = {
    "devfolio": Attribution("Devfolio"),
    "unstop": Attribution("Unstop"),
    "luma": Attribution("Luma"),
    "tecnico": Attribution("Técnico"),
    "hackster": Attribution("Hackster"),
    "hackclub": Attribution(
        "Hack Club", "Hack Club Hackathons", "https://hackathons.hackclub.com/"
    ),
    "hackathonmaxxing": Attribution(
        "hackathonmaxxing", "via hackathonmaxxing.com", "https://www.hackathonmaxxing.com/"
    ),
    # dev.events: sem página de termos; o FAQ convida a seguir o RSS. Cinzento a favor,
    # com crédito, porque é um agregador e os factos vêm da curadoria deles (D59).
    "devevents": Attribution("dev.events", "via dev.events", "https://dev.events/"),
}

_FORMAT_PT = {"remote": "Online", "in_person": "Presencial", "hybrid": "Híbrido"}


def publishable(ranked: list[Ranked]) -> list[Ranked]:
    rows = [r for r in ranked if r.status in OPEN_STATUSES and r.item.source in PUBLISHABLE]
    return sorted(rows, key=lambda r: r.rank or 0)


def _money(amount: int, currency: str | None) -> str:
    s = f"{amount:,}".replace(",", " ")
    return f"{s} {currency}" if currency else s


def _row(n: int, r: Ranked) -> str:
    it = r.item
    att = PUBLISHABLE[it.source]
    start = parse_when(it.starts_at)
    end = parse_when(it.ends_at, end=True)
    if start:
        when = fmt_span(local_day(start), local_day(end) if end else None)
    elif end:
        when = "até " + fmt_day(local_day(end))
    else:
        when = "—"
    where = _FORMAT_PT.get(it.format or "", "—")
    if it.format in ("in_person", "hybrid") and it.location:
        where += f" · {it.location}"
    prize = _money(it.prize_total, it.prize_currency) if it.prize_total else "—"
    deadline = fmt_day(date.fromisoformat(r.deadline)) if r.deadline else "—"
    if att.credit and att.credit_url:
        src = (
            f'{escape(att.label)}<br><a class="credit" href="{escape(att.credit_url)}">'
            f"{escape(att.credit)}</a>"
        )
    else:
        src = escape(att.label)
    return (
        "<tr>"
        f'<td class="n">{n}</td>'
        f'<td class="name"><a href="{escape(it.url)}" rel="nofollow">{escape(it.name)}</a></td>'
        f'<td data-l="Datas">{escape(when)}</td>'
        f'<td data-l="Formato">{escape(where)}</td>'
        f'<td data-l="Prémio" class="num">{escape(prize)}</td>'
        f'<td data-l="Prazo">{escape(deadline)}</td>'
        f'<td data-l="Fonte">{src}</td>'
        "</tr>"
    )


CSS = """
:root{--bg:#fbfaf8;--fg:#1f1d1a;--muted:#6b665e;--line:#e6e2dc;--accent:#1f3b66;--row:#f4f1ec}
@media (prefers-color-scheme:dark){:root{--bg:#161514;--fg:#ece8e2;--muted:#a19b92;
--line:#2c2a27;--accent:#8fb3ff;--row:#1d1c1a}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);
font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:1080px;margin:0 auto;padding:32px 16px 48px}
h1{font-size:26px;margin:0 0 4px;letter-spacing:-.01em}
p{margin:8px 0;color:var(--muted);max-width:70ch}
a{color:var(--accent)}
table{width:100%;border-collapse:collapse;margin-top:24px;font-size:14px}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-weight:600;color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.04em}
tbody tr:hover{background:var(--row)}
td.n{color:var(--muted);width:2.5em}
td.num{white-space:nowrap;font-variant-numeric:tabular-nums}
td.name a{font-weight:600;text-decoration:none}
td.name a:hover{text-decoration:underline}
a.credit{font-size:12px;color:var(--muted)}
footer{margin-top:32px;font-size:13px;color:var(--muted)}
footer li{margin:4px 0}
@media (max-width:720px){
 thead{display:none}
 table,tbody,tr,td{display:block;width:100%}
 tr{border-bottom:1px solid var(--line);padding:10px 0}
 td{border:0;padding:2px 0}
 td.n{display:none}
 td[data-l]::before{content:attr(data-l) ": ";color:var(--muted)}
}
"""


def render(ranked: list[Ranked], *, generated_at: datetime, fx_day: str) -> str:
    rows = publishable(ranked)
    body = "\n".join(_row(i, r) for i, r in enumerate(rows, start=1))
    stamp = generated_at.astimezone(LISBON)
    credits = "\n".join(
        f'<li><a href="{escape(a.credit_url)}">{escape(a.credit)}</a></li>'
        for a in PUBLISHABLE.values()
        if a.credit and a.credit_url
    )
    sources = ", ".join(a.label for a in PUBLISHABLE.values())
    return f"""<!DOCTYPE html>
<html lang="pt-PT">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Hackathon Radar</title>
<meta name="description"
 content="Hackathons abertos, ordenados por prémio por inscrito e por hora.">
<style>{CSS}</style>
</head>
<body>
<main>
<h1>Hackathon Radar</h1>
<p>Hackathons com inscrições abertas, para quem está em Lisboa ou participa online.
Ordem: prémio em euros ÷ inscritos ÷ horas estimadas. É uma heurística, não uma previsão.</p>
<p>Só factos e o link para a página original. Confirma sempre as regras na fonte.</p>
<table>
<thead><tr><th>#</th><th>Evento</th><th>Datas</th><th>Formato</th><th>Prémio</th>
<th>Prazo</th><th>Fonte</th></tr></thead>
<tbody>
{body}
</tbody>
</table>
<footer>
<p>{len(rows)} eventos. Atualizado a {fmt_day(stamp.date())}, {stamp:%H:%M} (Lisboa).
Câmbio do BCE de {escape(fx_day)}, só para ordenar; os prémios aparecem na moeda da fonte.</p>
<p>Fontes: {escape(sources)}. Créditos pedidos pelas fontes:</p>
<ul>
{credits}
</ul>
<p>Se gerires uma destas fontes e quiseres que um evento saia, abre um issue no repositório.</p>
<p><a href="saude.html">Saúde do pipeline</a>: o último run de cada fonte, erros e latências.</p>
</footer>
</main>
</body>
</html>
"""


def write(path: Path, html: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")
    # O GitHub Pages ignora o Jekyll com este ficheiro (a página já é HTML final).
    (path.parent / ".nojekyll").write_text("", encoding="utf-8")
