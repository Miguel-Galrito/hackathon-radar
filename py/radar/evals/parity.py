"""Paridade com a pesquisa manual (a tarefa semanal `hackathons-semanal`).

Durante 2 semanas, o pipeline e a tarefa correm em paralelo. Esta comparação
diz que linhas da pesquisa manual o radar também encontrou (revocação) e o que
o radar encontrou que a manual não tinha. É a mesma ideia da paridade TED×BOSA:
só se desliga o processo antigo quando o novo apanha o que ele apanhava.

A pesquisa manual chega como uma tabela (lista de linhas, com o cabeçalho na
primeira), lida do separador "Hackathons" da Sheet ou da cópia em JSON.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from radar.rank import OPEN_STATUSES, Ranked
from radar.text import name_key, url_key

_MANUAL_NAME = 1  # B
_MANUAL_LINK = 18  # S


@dataclass
class Parity:
    manual_total: int = 0
    matched: list[tuple[str, str]] = field(default_factory=list)  # (nome manual, fonte)
    missing: list[tuple[str, str]] = field(default_factory=list)  # (nome manual, host)
    radar_only_open: int = 0

    @property
    def recall(self) -> float:
        return len(self.matched) / self.manual_total if self.manual_total else 0.0

    def missing_by_host(self) -> Counter[str]:
        return Counter(h for _, h in self.missing)


def _host(u: str) -> str:
    h = urlsplit(u).netloc.lower().removeprefix("www.")
    parts = h.split(".")
    return ".".join(parts[-2:]) if len(parts) >= 2 else h


# Palavras que não identificam um evento ("Hackathon" sozinho não é um nome).
_GENERIC = frozenset(
    [
        "hackathon",
        "hackathons",
        "hack",
        "hacks",
        "challenge",
        "competition",
        "contest",
        "the",
        "a",
        "an",
        "of",
        "for",
        "and",
        "de",
        "do",
        "da",
        "dos",
        "das",
        "e",
        "global",
        "ai",
        "ia",
        "online",
        "international",
        "national",
    ]
)


def _contained(a: str, b: str) -> bool:
    short, long_ = sorted((a, b), key=len)
    if not short or f" {short} " not in f" {long_} ":
        return False
    informative = [t for t in short.split() if t not in _GENERIC and not t.isdigit()]
    return sum(len(t) for t in informative) >= 6


def compare(manual: list[list[object]], ranked: list[Ranked]) -> Parity:
    by_url = {url_key(r.item.url): r for r in ranked}
    by_name = {name_key(r.item.name): r for r in ranked}
    # Um duplicado conta como o item que ficou no lugar dele.
    by_key = {f"{r.item.source}:{r.item.source_id}": r for r in ranked}
    p = Parity()
    hit: set[tuple[str, str]] = set()
    for row in manual[1:]:
        name = str(row[_MANUAL_NAME]) if len(row) > _MANUAL_NAME else ""
        link = str(row[_MANUAL_LINK]) if len(row) > _MANUAL_LINK else ""
        if not name and not link:
            continue
        p.manual_total += 1
        r = by_url.get(url_key(link)) or by_name.get(name_key(name))
        if r is None:
            # Um nome dentro do outro, em palavras inteiras: "TecStorm'27" está em
            # "Maratona Tecnológica TecStorm'27".
            nk = name_key(name)
            r = next((x for k, x in by_name.items() if _contained(nk, k)), None)
        if r is None:
            p.missing.append((name, _host(link) if link else "?"))
        else:
            if r.duplicate_of:
                r = by_key.get(r.duplicate_of, r)
            p.matched.append((name, r.item.source))
            hit.add(r.item.key)
    p.radar_only_open = sum(
        1 for r in ranked if r.status in OPEN_STATUSES and r.item.key not in hit
    )
    return p
