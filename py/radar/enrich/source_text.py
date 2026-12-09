"""O texto que a LLM lê: o texto livre do registo bruto, limpo de HTML.

As citações de cada campo são verificadas contra este texto, por isso a
limpeza tem de ser determinística: o mesmo bruto dá sempre o mesmo texto.
"""

from __future__ import annotations

import html
import json
import re
import sqlite3
from dataclasses import dataclass

# Campos de texto livre por fonte (ver docs/BLUEPRINT.md). O MLH, o Hack Club,
# o Hackster e a Zindi não guardam descrição: não há nada para extrair.
TEXT_FIELDS = ("details", "description", "desc", "summary", "text")
MAX_CHARS = 12_000  # ~3k tokens; o resto corta-se (a mediana do Unstop é ~3 000)

_BLOCK = re.compile(r"</?(p|div|br|li|ul|ol|h[1-6]|tr|table|section)[^>]*>", re.I)
_TAG = re.compile(r"<[^>]+>")


def clean(raw: str) -> str:
    """HTML → texto com quebras de linha simples e espaços normalizados."""
    s = _BLOCK.sub("\n", raw)
    s = _TAG.sub(" ", s)
    s = html.unescape(s).replace("\xa0", " ")
    lines = [re.sub(r"[ \t\r\f\v]+", " ", ln).strip() for ln in s.split("\n")]
    out: list[str] = []
    for ln in lines:
        if ln or (out and out[-1]):
            out.append(ln)
    return "\n".join(out).strip()


def norm(s: str) -> str:
    """Forma usada para comparar citações: minúsculas, espaços, aspas e travessões
    normalizados, e sem os marcadores de Markdown (`*`, `_`, `` ` ``, `#`). O texto
    das fontes vem muitas vezes em Markdown (`**36 hours**`) e o modelo cita-o sem
    os asteriscos: as palavras e a ordem continuam a ter de bater (D39)."""
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"')
    s = s.replace("”", '"').replace("–", "-").replace("—", "-")
    s = re.sub(r"[*_`#]+", "", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def quote_found(quote: str | None, text: str) -> bool:
    """A citação existe mesmo no texto? (verificado por código, não pela LLM)."""
    if not quote:
        return False
    q = norm(quote).strip(" .…\"'")
    return len(q) >= 3 and q in norm(text)


def name_found(name: str | None, text: str) -> bool:
    """Um nome (ex.: um patrocinador) aparece no texto? Mais curto do que uma citação
    pode ser (".cv", "AWS"), por isso basta ter 2 caracteres depois de normalizado."""
    n = norm(name or "")
    return len(n) >= 2 and n in norm(text)


@dataclass(frozen=True)
class SourceText:
    source: str
    source_id: str
    content_hash: str
    name: str
    text: str

    @property
    def key(self) -> tuple[str, str]:
        return (self.source, self.source_id)


def build(name: str, body: dict) -> str:
    parts = [clean(str(body[k])) for k in TEXT_FIELDS if isinstance(body.get(k), str) and body[k]]
    return "\n\n".join(p for p in parts if p)[:MAX_CHARS]


def load(conn: sqlite3.Connection, min_chars: int = 200) -> list[SourceText]:
    """Os itens com texto livre suficiente, no estado atual (content_hash de hackathons)."""
    rows = conn.execute(
        """SELECT h.source, h.source_id, h.content_hash, h.name, r.body FROM hackathons h
           JOIN raw_snapshots r ON r.source = h.source AND r.source_id = h.source_id
                               AND r.content_hash = h.content_hash
           WHERE h.kind != 'watch' ORDER BY h.source, h.source_id"""
    )
    out = []
    for r in rows:
        body = json.loads(r["body"])
        if not isinstance(body, dict):
            continue
        text = build(r["name"], body)
        if len(text) >= min_chars:
            out.append(SourceText(r["source"], r["source_id"], r["content_hash"], r["name"], text))
    return out
