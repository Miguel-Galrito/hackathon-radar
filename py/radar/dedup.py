"""Duplicados entre fontes: só uma regra simples (Fase 2).

A deduplicação a sério (embeddings + regras, com precisão e revocação medidas)
é da Fase 4. Aqui só se juntam os casos óbvios, para o ranking e a Sheet não
mostrarem o mesmo evento duas vezes:

1. o mesmo URL (sem esquema, www., query e barra final); ou
2. o mesmo dia de início em Lisboa **e** nomes iguais, ou um nome que começa
   pelo outro (com pelo menos 8 caracteres). Ex.: "AI Hacking Lisbon" e
   "AI Hacking Lisbon: 2 Challenges. Win $15 Gift Cards!", no mesmo dia.

Em cada grupo fica o item da fonte primária (a ordem de SOURCE_PRIORITY); os
outros ficam marcados como duplicados desse.
"""

from __future__ import annotations

from radar.db import Item
from radar.text import local_day, name_key, parse_when, url_key

# Fontes primárias primeiro; os agregadores (hackathonmaxxing) no fim.
SOURCE_PRIORITY = (
    "devfolio",
    "unstop",
    "luma",
    "tecnico",
    "hackster",
    "zindi",
    "topcoder",
    "mlh",
    "hackclub",
    "hackathonmaxxing",
)

MIN_PREFIX = 8


def _priority(it: Item) -> tuple[int, int, str]:
    try:
        p = SOURCE_PRIORITY.index(it.source)
    except ValueError:
        p = len(SOURCE_PRIORITY)
    filled = sum(
        v not in (None, (), "")
        for v in (it.prize_total, it.participants, it.registration_deadline, it.location)
    )
    return (p, -filled, it.source_id)


def _same_name(na: str, nb: str) -> bool:
    """O mesmo nome, ou um que começa pelo outro (chaves de `name_key`)."""
    if na == nb:
        return True
    short, long_ = sorted((na, nb), key=len)
    return len(short) >= MIN_PREFIX and long_.startswith(short + " ")


def _same(a: Item, b: Item) -> bool:
    """A regra par a par. O `find_duplicates` aplica-a por grupos."""
    if url_key(a.url) and url_key(a.url) == url_key(b.url):
        return True
    sa, sb = parse_when(a.starts_at), parse_when(b.starts_at)
    if sa is None or sb is None or local_day(sa) != local_day(sb):
        return False
    return _same_name(name_key(a.name), name_key(b.name))


def find_duplicates(items: list[Item]) -> dict[tuple[str, str], tuple[str, str]]:
    """Devolve {chave do duplicado: chave do item que fica}."""
    parent = {it.key: it.key for it in items}

    def root(k: tuple[str, str]) -> tuple[str, str]:
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    # As chaves calculam-se uma vez por item e só se comparam os itens que podem ser o
    # mesmo (o mesmo URL, ou o mesmo dia de início). Comparar todos os pares custava
    # 37 s com 780 itens (D81); as regras são as do `_same`.
    by_url: dict[str, list[Item]] = {}
    by_day: dict[object, list[tuple[Item, str]]] = {}
    for it in items:
        if u := url_key(it.url):
            by_url.setdefault(u, []).append(it)
        if (start := parse_when(it.starts_at)) is not None:
            by_day.setdefault(local_day(start), []).append((it, name_key(it.name)))
    for same_url in by_url.values():
        for it in same_url[1:]:
            parent[root(same_url[0].key)] = root(it.key)
    for same_day in by_day.values():
        for i, (a, na) in enumerate(same_day):
            for b, nb in same_day[i + 1 :]:
                if _same_name(na, nb):
                    parent[root(a.key)] = root(b.key)

    groups: dict[tuple[str, str], list[Item]] = {}
    for it in items:
        groups.setdefault(root(it.key), []).append(it)

    dups: dict[tuple[str, str], tuple[str, str]] = {}
    for members in groups.values():
        if len(members) < 2:
            continue
        keep = min(members, key=_priority)
        for m in members:
            if m.key != keep.key:
                dups[m.key] = keep.key
    return dups
