"""Revocação do filtro "é um hackathon?" do Go (T7, D63).

O Luma e o Unstop filtram por regras (`extract.LooksLikeHackathon`) e, desde a migração
0006, o Go grava os itens que deita fora na tabela `rejected` (só factos, a regra e um
excerto do texto). O Python só a lê: o *authorizer* de `radar.db` recusa escritas nela.

Aqui está a medição, sem ninguém marcar à mão:
1. `sample` e `batches`: uma amostra (todos, se forem ≤ 200; senão 200 com a semente 63),
   baralhada com a mesma semente, em lotes de 25 com ids opacos (r001…), no formato dos
   lotes do teste 2 (D58);
2. `check`: o verificador das marcações de cada juiz (formato e citações à letra);
3. `evaluate`: o acordo entre os dois juízes em `is_hackathon.value` (kappa e AC1) e a
   fração de rejeitados que afinal são hackathons, com o IC de Wilson.
"""

from __future__ import annotations

import json
import random
import sqlite3
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from radar.enrich.source_text import quote_found
from radar.evals import agreement as ag
from radar.evals.bakeoff import wilson

SEED = 63
SAMPLE_MAX = 200
PER_BATCH = 25
PREFIX = "r"
FIELD = "is_hackathon.value"
KINDS = ("hackathon", "competition", "meetup", "workshop", "course", "conference", "other")
PLATFORM = {"remote": "online", "in_person": "presencial", "hybrid": "híbrido"}
QUOTE_MAX = 200
OPUS, SONNET = ".out.jsonl", ".son.jsonl"


@dataclass(frozen=True)
class Rejected:
    """Uma linha de `rejected` (o significado de cada coluna está no BLUEPRINT)."""

    source: str
    source_id: str
    name: str
    url: str
    format: str | None
    rule: str
    excerpt: str
    run_id: str

    @property
    def key(self) -> str:
        return f"{self.source}:{self.source_id}"


def load(conn: sqlite3.Connection) -> list[Rejected]:
    """Os rejeitados que nunca entraram em `hackathons`, por ordem de chave.

    Um item que um run rejeitou e outro aceitou (a descrição mudou, ou o filtro) já não
    é um falso negativo do filtro atual: fica de fora."""
    rows = conn.execute(
        """SELECT r.source, r.source_id, r.name, r.url, r.format, r.rule, r.excerpt, r.run_id
           FROM rejected r
           WHERE NOT EXISTS (SELECT 1 FROM hackathons h
                             WHERE h.source = r.source AND h.source_id = r.source_id)
           ORDER BY r.source, r.source_id"""
    )
    return [Rejected(*r) for r in rows]


def sample(items: Iterable[Rejected], n: int = SAMPLE_MAX, seed: int = SEED) -> list[Rejected]:
    """Todos os itens (se forem ≤ n) ou n sorteados, baralhados com a semente.

    Baralhar mistura as fontes nos lotes, para cada lote parecer-se com o todo."""
    pool = sorted(items, key=lambda r: r.key)
    rng = random.Random(seed)
    picked = pool if len(pool) <= n else rng.sample(pool, n)
    picked = list(picked)
    rng.shuffle(picked)
    return picked


def batches(
    items: list[Rejected], per_batch: int = PER_BATCH, prefix: str = PREFIX
) -> tuple[list[list[dict]], dict[str, str]]:
    """Os lotes para os juízes (id, name, platform_format, text) e o mapa id → fonte:id."""
    rows, mapping = [], {}
    for i, it in enumerate(items, 1):
        rid = f"{prefix}{i:03d}"
        mapping[rid] = it.key
        rows.append(
            {
                "id": rid,
                "name": it.name,
                "platform_format": f"{it.source}: {PLATFORM.get(it.format or '', 'não diz')}",
                "text": it.excerpt,
            }
        )
    return [rows[i : i + per_batch] for i in range(0, len(rows), per_batch)], mapping


def write_batches(
    folder: Path, lots: list[list[dict]], mapping: dict[str, str], prefix: str = PREFIX
) -> list[Path]:
    """Grava <prefixo>1.jsonl… e mapa.json. Recusa-se se já houver marcações de juízes:
    a amostra não se refaz depois de alguém a ter visto."""
    folder.mkdir(parents=True, exist_ok=True)
    marked = sorted(folder.glob(f"*{OPUS}")) + sorted(folder.glob(f"*{SONNET}"))
    if marked:
        raise FileExistsError(f"{folder} já tem marcações ({marked[0].name}); não refaço a amostra")
    for old in folder.glob(f"{prefix}*.jsonl"):
        old.unlink()  # lotes de uma amostra anterior, ainda sem marcações
    paths = []
    for b, lot in enumerate(lots, 1):
        p = folder / f"{prefix}{b}.jsonl"
        lines = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in lot)
        p.write_bytes(lines.encode("utf-8"))
        paths.append(p)
    (folder / "mapa.json").write_bytes(json.dumps(mapping, indent=1).encode("utf-8"))
    return paths


# ── Verificador das marcações ────────────────────────────────────────────────

KEYS = ["id", "is_hackathon", "doubt"]
SUB = ["quote", "value", "kind"]


def check(lot: list[dict], marks: list[dict]) -> list[str]:
    """Problemas de formato nas marcações de um juiz para um lote. Não diz se a marcação
    está certa: só se o ficheiro é válido e se as citações existem à letra no texto."""
    probs: list[str] = []
    if [r["id"] for r in lot] != [m.get("id") for m in marks]:
        probs.append("os ids ou a ordem não batem com o lote")
    texts = {r["id"]: r["text"] for r in lot}
    for m in marks:
        rid = m.get("id")
        if list(m) != KEYS:
            probs.append(f"{rid}: chaves {list(m)}, esperava {KEYS}")
            continue
        ih = m["is_hackathon"]
        if not isinstance(ih, dict) or list(ih) != SUB:
            probs.append(
                f"{rid}: is_hackathon com chaves {list(ih) if isinstance(ih, dict) else ih}"
            )
            continue
        value, kind, quote = ih["value"], ih["kind"], ih["quote"]
        if not isinstance(value, bool):
            probs.append(f"{rid}: value tem de ser true ou false")
        if kind not in KINDS:
            probs.append(f"{rid}: kind {kind!r} não é um de {KINDS}")
        elif isinstance(value, bool) and value != (kind == "hackathon"):
            probs.append(f"{rid}: value {value} não bate com kind {kind!r}")
        text = texts.get(rid, "")
        if m["doubt"] is not None and not (isinstance(m["doubt"], str) and m["doubt"].strip()):
            probs.append(f"{rid}: doubt é texto ou null")
        if quote is None:
            if text.strip():
                probs.append(f"{rid}: falta a quote (só pode ser null com o text vazio)")
            elif not m["doubt"]:
                probs.append(f"{rid}: com o text vazio, o doubt diz porquê")
            continue
        if not isinstance(quote, str) or "\n" in quote or len(quote) > QUOTE_MAX:
            probs.append(f"{rid}: quote com várias linhas ou com mais de {QUOTE_MAX} caracteres")
        elif not quote_found(quote, text):
            probs.append(f"{rid}: quote não encontrada no text: {quote[:60]!r}")
    return probs


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


# ── Avaliação ────────────────────────────────────────────────────────────────


@dataclass
class Rate:
    """A fração de hackathons num grupo de rejeitados."""

    n: int  # itens com as duas marcações
    hackathons: int  # rótulo final true (acordo dos juízes, ou decisão do Miguel)
    decided: int  # itens com rótulo final
    undecided: int  # desacordos sem decisão

    @property
    def rate(self) -> float | None:
        return self.hackathons / self.decided if self.decided else None

    @property
    def wilson(self) -> tuple[float, float]:
        return wilson(self.hackathons, self.decided)

    @property
    def bounds(self) -> tuple[float, float]:
        """Os desacordos sem decisão contados todos como não, e todos como sim."""
        if not self.n:
            return (0.0, 0.0)
        return (self.hackathons / self.n, (self.hackathons + self.undecided) / self.n)


@dataclass
class Report:
    agreement: ag.Agreement
    kind_agree: int
    overall: Rate
    by_group: dict[str, Rate]
    hackathons: list[dict] = field(default_factory=list)
    disagreements: list[dict] = field(default_factory=list)
    population: dict[str, int] = field(default_factory=dict)


def _labels(m: dict) -> dict:
    return {"is_hackathon": m["is_hackathon"]}


def evaluate(
    lots: Mapping[str, dict],
    opus: Mapping[str, dict],
    sonnet: Mapping[str, dict],
    mapping: Mapping[str, str],
    rules: Mapping[str, str] | None = None,
    decisions: Mapping[str, bool] | None = None,
    population: Mapping[str, int] | None = None,
) -> Report:
    """Opus × Sonnet em `is_hackathon.value` e a fração de hackathons nos rejeitados.

    `lots`, `opus` e `sonnet` vêm por id opaco (r001…). Onde os juízes concordam, fica o
    valor deles; onde discordam, a decisão do Miguel em `decisions[id]`, se houver; sem
    ela, o item fica por decidir e entra só nos limites (`Rate.bounds`). Os grupos são a
    fonte e a regra (`rules[fonte:id]`)."""
    decisions = decisions or {}
    rules = rules or {}
    ids = sorted(set(opus) & set(sonnet) & set(lots))
    pairs = [(_labels(opus[i]), _labels(sonnet[i])) for i in ids]
    agreement = ag.compare(pairs, FIELD)
    kind_agree = sum(
        opus[i]["is_hackathon"]["kind"] == sonnet[i]["is_hackathon"]["kind"] for i in ids
    )

    groups: dict[str, list[tuple[str, bool | None]]] = {"todos": []}
    hackathons, disagreements = [], []
    for i in ids:
        a, b = opus[i]["is_hackathon"], sonnet[i]["is_hackathon"]
        key = mapping[i]
        if a["value"] == b["value"]:
            final: bool | None = a["value"]
        else:
            final = decisions.get(i)
            disagreements.append(
                {
                    "id": i,
                    "key": key,
                    "name": lots[i]["name"],
                    "decided": final,
                    "opus": a["value"],
                    "opus_kind": a["kind"],
                    "opus_quote": a["quote"],
                    "opus_doubt": opus[i].get("doubt"),
                    "sonnet": b["value"],
                    "sonnet_kind": b["kind"],
                    "sonnet_quote": b["quote"],
                    "sonnet_doubt": sonnet[i].get("doubt"),
                }  # fmt: skip
            )
        if final:
            hackathons.append(
                {
                    "id": i,
                    "key": key,
                    "name": lots[i]["name"],
                    "kinds": sorted({a["kind"], b["kind"]}),
                    "quote": a["quote"] or b["quote"],
                }  # fmt: skip
            )
        source = key.split(":", 1)[0]
        for g in ("todos", f"fonte={source}", f"regra={rules.get(key, '?')}"):
            groups.setdefault(g, []).append((i, final))

    def rate(rows: list[tuple[str, bool | None]]) -> Rate:
        done = [v for _, v in rows if v is not None]
        return Rate(len(rows), sum(done), len(done), len(rows) - len(done))

    by_group = {g: rate(rows) for g, rows in sorted(groups.items()) if g != "todos"}
    return Report(
        agreement=agreement,
        kind_agree=kind_agree,
        overall=rate(groups["todos"]),
        by_group=by_group,
        hackathons=hackathons,
        disagreements=disagreements,
        population=dict(population or {}),
    )


def _pct(x: float | None) -> str:
    return "—" if x is None else f"{x:.0%}"


def render(rep: Report) -> str:
    """O relatório em Markdown: acordo, fração com Wilson e os hackathons encontrados."""
    a = rep.agreement
    fmt = lambda x: "—" if x is None else f"{x:.2f}"  # noqa: E731
    lines = [
        f"## Opus × Sonnet em `{FIELD}` (n = {a.n})",
        "",
        "| acordo | kappa | AC1 | categoria dominante | conta | ≥ 0,8 | `kind` igual |",
        "|---|---|---|---|---|---|---|",
        f"| {a.agree}/{a.n} ({a.percent:.0%}) | {fmt(a.kappa)} | {fmt(a.ac1)} | {a.dominant:.0%} "
        f"| {a.metric} | {'sim' if a.passes else 'NÃO'} | {rep.kind_agree}/{a.n} |",
        "",
        "## Rejeitados que afinal são hackathons",
        "",
        "| grupo | n | hackathons | fração [Wilson 95%] | por decidir | limites | população |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, r in [("todos", rep.overall), *rep.by_group.items()]:
        lo, hi = r.wilson
        blo, bhi = r.bounds
        src = name.removeprefix("fonte=")
        pop = rep.population.get(src) if name.startswith("fonte=") else None
        if name == "todos" and rep.population:
            pop = sum(rep.population.values())
        est = ""
        if pop is not None and r.rate is not None:
            est = f"{pop} (≈ {r.rate * pop:.0f} [{lo * pop:.0f}–{hi * pop:.0f}] hackathons)"
        lines.append(
            f"| {name} | {r.n} | {r.hackathons}/{r.decided} | {_pct(r.rate)} "
            f"[{_pct(lo)}–{_pct(hi)}] | {r.undecided} | {_pct(blo)}–{_pct(bhi)} | {est or '—'} |"
        )
    lines += ["", f"## Hackathons nos rejeitados ({len(rep.hackathons)})", ""]
    lines += [
        f"- {h['id']} `{h['key']}` {h['name']} ({', '.join(h['kinds'])}): {h['quote']!r}"
        for h in rep.hackathons
    ]
    lines += ["", f"## Desacordos ({len(rep.disagreements)})", ""]
    lines += [
        f"- {d['id']} `{d['key']}` {d['name']}: Opus {d['opus']} ({d['opus_kind']}), "
        f"Sonnet {d['sonnet']} ({d['sonnet_kind']}); decidido: {d['decided']}"
        for d in rep.disagreements
    ]
    return "\n".join(lines) + "\n"


def load_marks(folder: Path, suffix: str) -> dict[str, dict]:
    """As marcações de um juiz, por id opaco, de todos os <lote><suffix> da pasta."""
    out: dict[str, dict] = {}
    for p in sorted(folder.glob(f"*{suffix}")):
        for m in read_jsonl(p):
            out[m["id"]] = m
    return out


def load_lots(folder: Path, prefix: str = PREFIX) -> dict[str, dict]:
    """Os itens dos lotes (<prefixo>N.jsonl), por id opaco."""
    out: dict[str, dict] = {}
    for p in sorted(folder.glob(f"{prefix}*.jsonl")):
        if p.name.endswith((OPUS, SONNET)):
            continue
        for r in read_jsonl(p):
            out[r["id"]] = r
    return out


def population(items: Iterable[Rejected]) -> dict[str, int]:
    return dict(Counter(it.source for it in items))
