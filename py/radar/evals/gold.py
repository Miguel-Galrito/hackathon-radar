"""Gold set: 150 itens marcados à mão, a verdade contra a qual se medem os modelos.

Processo (docs/PLANO.md, Fase 3):
1. `sample` escolhe 150 itens com texto, estratificados por fonte;
2. o Claude (Claude Code) pré-preenche cada campo com uma citação;
3. o Miguel revê e corrige cada item na página local (`radar-py review`).
Só os itens com `reviewed=True` contam como gold humano. Uma LLM-juiz sozinha
não é ground truth.

O ficheiro vive em `dados/gold/` (privado, fora do git): tem citações das
páginas das fontes, e algumas fontes não permitem reproduzir o texto.
"""

from __future__ import annotations

import json
import random
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from pydantic import ValidationError

from radar.enrich.schema import Extraction, verify_quotes
from radar.enrich.source_text import SourceText

GOLD_SIZE = 150
SEED = 20261208


def sample(items: list[SourceText], n: int = GOLD_SIZE, seed: int = SEED) -> list[SourceText]:
    """Estratificado por fonte: as fontes pequenas entram todas; o resto vem da maior,
    sorteado com semente fixa (o mesmo resultado em qualquer máquina)."""
    by: dict[str, list[SourceText]] = {}
    for it in sorted(items, key=lambda x: x.key):
        by.setdefault(it.source, []).append(it)
    rng = random.Random(seed)
    sizes = {s: len(v) for s, v in by.items()}
    quota = _proportional_with_floor(sizes, n)
    out: list[SourceText] = []
    for s, members in sorted(by.items()):
        out += members if quota[s] >= len(members) else rng.sample(members, quota[s])
    return sorted(out, key=lambda x: x.key)


DEV_SIZE = 50


def split(items: list[SourceText], dev_size: int = DEV_SIZE) -> tuple[set, set]:
    """(dev, teste): o dev é a amostra estratificada de `dev_size` (semente fixa) e
    serve para afinar o prompt; o teste é o resto e é o único que decide a adoção
    (DECISOES D38). As chaves são (source, source_id)."""
    dev = {st.key for st in sample(items, n=dev_size)}
    return dev, {st.key for st in items} - dev


def _proportional_with_floor(sizes: dict[str, int], n: int) -> dict[str, int]:
    """Cada fonte com ≤ n/len(fontes) itens entra toda; o que sobra divide-se pelas outras."""
    quota: dict[str, int] = {}
    left = dict(sizes)
    budget = n
    while left:
        fair = budget / len(left)
        small = {s: c for s, c in left.items() if c <= fair}
        if not small:
            total = sum(left.values())
            alloc = {s: int(budget * c / total) for s, c in left.items()}
            rest = budget - sum(alloc.values())
            for s in sorted(left, key=lambda s: -left[s])[:rest]:
                alloc[s] += 1
            quota.update(alloc)
            break
        quota.update(small)
        budget -= sum(small.values())
        for s in small:
            del left[s]
    return quota


@dataclass
class GoldItem:
    source: str
    source_id: str
    content_hash: str
    labels: dict
    prefilled_by: str = ""
    reviewed: bool = False
    reviewed_at: str | None = None
    notes: str = ""
    problems: list[str] = field(default_factory=list)

    @property
    def key(self) -> tuple[str, str]:
        return (self.source, self.source_id)

    def extraction(self) -> Extraction:
        return Extraction.model_validate(self.labels)


def load(path: Path) -> list[GoldItem]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(GoldItem(**json.loads(line)))
    return out


def save(path: Path, items: list[GoldItem]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(asdict(g), ensure_ascii=False, sort_keys=True) for g in items]
    tmp = path.with_suffix(".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    tmp.replace(path)


def check(labels: dict, text: str) -> list[str]:
    """Problemas de um conjunto de labels: esquema inválido ou citações que não existem."""
    try:
        ex = Extraction.model_validate(labels)
    except ValidationError as e:
        return [f"esquema: {err['loc']}: {err['msg']}" for err in e.errors()]
    _, _, bad = verify_quotes(ex, text)
    return [f"citação não encontrada: {b}" for b in bad]


_ID = re.compile(r"\b([a-z]+):([A-Za-z0-9:_-]{4,})")


def merge_prefill(prefill_dir: Path, existing: list[GoldItem], prefilled_by: str) -> list[GoldItem]:
    """Junta os lotes de pré-preenchimento ao gold. Um item já revisto nunca é
    substituído. As dúvidas de `duvidas.md` vão para `problems` do item certo."""
    by_key = {g.key: g for g in existing}
    for f in sorted(prefill_dir.glob("batch_*.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            d = json.loads(line)
            source, source_id = d["id"].split(":", 1)
            old = by_key.get((source, source_id))
            if old is not None and old.reviewed:
                continue
            by_key[(source, source_id)] = GoldItem(
                source=source,
                source_id=source_id,
                content_hash=d["content_hash"],
                labels=Extraction.model_validate(d["labels"]).model_dump(),
                prefilled_by=prefilled_by,
            )
    doubts = prefill_dir / "duvidas.md"
    if doubts.exists():
        for line in doubts.read_text(encoding="utf-8").splitlines():
            if not line.startswith("- "):
                continue
            for m in _ID.finditer(line):
                prefix = f"{m.group(1)}:{m.group(2)}"
                for key, g in by_key.items():
                    gid = f"{key[0]}:{key[1]}"
                    matches = gid == prefix or gid.startswith(prefix)
                    if matches and not g.reviewed and line[2:] not in g.problems:
                        g.problems.append(line[2:])
    return sorted(by_key.values(), key=lambda g: g.key)
