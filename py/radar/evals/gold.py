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
    # Quem decidiu os desacordos: "" (ninguém), "humano" ou "llm-judge:<modelo>" (D41).
    # `reviewed` continua a querer dizer "revisto por um humano".
    adjudicated_by: str = ""
    adjudications: dict = field(default_factory=dict)  # campo → {"choice", "winner", "reason"}
    # "" = o gold de afinação original (dev 50 / teste 100, por `split()`); "test2",
    # "test3"… = um teste novo marcado pelos juízes (`TESTS`). Um teste por medir nunca
    # entra na afinação; depois de medido fica gasto e passa a contar como afinação.
    split: str = ""

    @property
    def key(self) -> tuple[str, str]:
        return (self.source, self.source_id)

    def extraction(self) -> Extraction:
        return Extraction.model_validate(self.labels)


@dataclass(frozen=True)
class JudgedTest:
    """Um teste novo, marcado por dois juízes LLM às cegas (D58, D70).

    `name` é o valor de `GoldItem.split`; `decision`, o pré-registo; `id_prefix`, o
    prefixo dos ids opacos dos lotes dos juízes ("n001"…). Os ficheiros e o rótulo de
    `adjudicated_by` saem daqui, para que um teste novo seja só uma linha em `TESTS`."""

    name: str
    decision: str
    id_prefix: str

    @property
    def number(self) -> str:
        return self.name.removeprefix("test")

    @property
    def title(self) -> str:
        return f"teste {self.number} ({self.decision})"

    @property
    def labeler(self) -> str:
        """O início de `adjudicated_by` (mais "+miguel" ou "+opus-desempata")."""
        return f"juizes-{self.decision.lower()}:opus+sonnet"

    @property
    def list_name(self) -> str:
        return f"teste{self.number}.txt"

    @property
    def disagreements_name(self) -> str:
        return f"desacordos_{self.decision.lower()}.json"

    @property
    def decisions_name(self) -> str:
        return f"decisoes_miguel_{self.decision.lower()}.json"

    @property
    def backup_name(self) -> str:
        return f"gold.antes-teste{self.number}.jsonl"


TESTS = {
    t.name: t
    for t in (
        JudgedTest("test2", "D58", "n"),
        JudgedTest("test3", "D70", "t"),
        JudgedTest("test4", "D80", "u"),  # mede-se com a regra orientada à decisão
    )
}
# Os testes que se medem pela regra D80 (decisões do ranking), não pela D30.
DECISION_RULE_TESTS = ("test4",)
# Testes já medidos: a medição única foi feita, e os itens passam a ser de afinação
# (o teste 2 desde a D68). `--split test2` continua a reproduzir a D58.
SPENT_TESTS = ("test2", "test3", "test4")  # test3: 17/12/2026 (D70); test4: 23/12/2026 (D80)
# As divisões que a linha de comandos aceita (`bakeoff`, `review`).
SPLITS = ("all", "dev", "test", *TESTS)


def is_tuning(g: GoldItem) -> bool:
    """Um item de afinação: do gold original ou de um teste gasto. Um teste por medir
    nunca entra, para que nada se afine a olhar para ele."""
    return g.split == "" or g.split in SPENT_TESTS


def in_split(g: GoldItem, split: str) -> bool:
    """Se o item entra na divisão pedida:
    - "all": a afinação toda (o gold original e os testes gastos; 346 itens na D68);
    - "dev" e "test": os itens sem `split`, que `split()` divide depois (D38), como antes;
    - "test2", "test3"…: só os itens desse teste."""
    if split == "all":
        return is_tuning(g)
    if split in ("dev", "test"):
        return g.split == ""
    if split in TESTS:
        return g.split == split
    raise ValueError(f"divisão desconhecida: {split!r} (conheço {', '.join(SPLITS)})")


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


def apply_judgments(
    items: list[GoldItem],
    cases: dict[str, dict],
    decisions: dict[str, dict],
    mapping: dict[str, dict],
    judge: str,
) -> tuple[int, dict[str, int]]:
    """Aplica as decisões cegas de um LLM-juiz aos desacordos do gold.

    `cases[id]["fields"][campo]` tem as candidatas A e B; `mapping[id]` diz qual é o
    "gemini" e qual é o "pre" (pré-preenchimento). "A"/"B" escolhe essa candidata,
    "ambos" mantém o pré-preenchimento, "nenhum" usa o valor e a citação do juiz.
    Itens revistos por um humano nunca são tocados. Devolve (itens mudados,
    contagem de vencedores: gemini, pre, ambos, nenhum)."""
    wins = {"gemini": 0, "pre": 0, "ambos": 0, "nenhum": 0}
    changed = 0
    by_id = {f"{g.source}:{g.source_id}": g for g in items}
    for gid, dec in decisions.items():
        g = by_id.get(gid)
        if g is None or g.reviewed or gid not in cases:
            continue
        labels = dict(g.labels)
        for fld, d in dec["fields"].items():
            choice = d["choice"]
            if choice in ("A", "B"):
                winner = mapping[gid][choice]
                value = cases[gid]["fields"][fld][choice]
            elif choice == "nenhum":
                winner = "nenhum"
                value = {**d.get("value", {}), "quote": d.get("quote")}
            else:
                winner, value = "ambos", labels.get(fld, {})
            wins[winner] += 1
            labels[fld] = value
            g.adjudications[fld] = {"choice": choice, "winner": winner, "reason": d["reason"]}
        new = Extraction.model_validate(labels).model_dump()
        if new != g.labels:
            changed += 1
        g.labels = new
        g.adjudicated_by = judge
        # As notas de desacordo dão lugar à decisão do juiz, visível na página de revisão.
        g.problems = [p for p in g.problems if not p.startswith("Desacordo com ")]
        g.problems += [
            f"Juiz ({judge}) em {fld}: {a['winner']} · {a['reason']}"
            for fld, a in g.adjudications.items()
        ]
    return changed, wins


def merge_fields(prefill_dir: Path, items: list[GoldItem], fields: tuple[str, ...]) -> int:
    """Junta ao gold só os `fields` de um pré-preenchimento novo (ex.: os campos do x3).
    Não toca nos outros campos nem em itens revistos por um humano. Devolve quantos mudou."""
    by_key = {g.key: g for g in items}
    changed = 0
    for f in sorted(prefill_dir.glob("batch_*.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            d = json.loads(line)
            source, source_id = d["id"].split(":", 1)
            g = by_key.get((source, source_id))
            if g is None or g.reviewed or g.content_hash != d["content_hash"]:
                continue
            labels = dict(g.labels)
            for fld in fields:
                labels[fld] = d["labels"].get(fld, {})
            new = Extraction.model_validate(labels).model_dump()
            if new != g.labels:
                g.labels = new
                changed += 1
    return changed


STAR = "★ Para o Miguel: "


def review_queue(items: list[GoldItem], n: int = 20, seed: int = SEED) -> list[tuple[str, str]]:
    """Sorteia `n` decisões do LLM-juiz (item, campo) para um humano confirmar (T3).

    Marca cada uma com uma nota ★, que põe o item no topo da página de revisão.
    Correr outra vez substitui as notas ★ antigas. Devolve a lista sorteada."""
    pool = sorted(
        (f"{g.source}:{g.source_id}", fld)
        for g in items
        if g.adjudicated_by and not g.reviewed
        for fld in g.adjudications
    )
    picked = random.Random(seed).sample(pool, min(n, len(pool)))
    by_id = {f"{g.source}:{g.source_id}": g for g in items}
    for g in items:
        g.problems = [p for p in g.problems if not p.startswith(STAR)]
    for gid, fld in picked:
        a = by_id[gid].adjudications[fld]
        by_id[gid].problems.insert(
            0, f"{STAR}confirma o campo {fld} (o juiz escolheu: {a['winner']})"
        )
    return sorted(picked)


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
