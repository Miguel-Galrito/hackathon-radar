"""Concorrência prevista (Fase 4, ponto 1; D67).

Prevê quantos dos inscritos de um evento chegam a submeter, com o histórico de
eventos terminados da tabela `past_events` (escrita pelo Go: `radar backfill`).
O alvo é `submitters` (pessoas que submeteram) quando a fonte o dá, senão
`submissions` (entregas).

A comparação segue o pré-registo da D67, escrito antes de treinar:
- divisão temporal: teste = os eventos que acabam a partir do quantil 80% do
  `ends_at`; a validação (para afinar) são os últimos 20% do treino;
- B1 = mediana da razão submissões ÷ inscritos por fonte; B2 = por fonte e
  categoria (informativa);
- candidato = LightGBM sobre a razão, com perda L1 e peso = inscritos (o que
  minimiza o MAE em submissões); o MLP em PyTorch é só informativo;
- ganho = MAE do LightGBM < MAE da B1 e o IC 95% do bootstrap emparelhado da
  diferença todo abaixo de 0.

O LightGBM e o PyTorch vêm do grupo opcional `ml` (`uv sync --group ml`) e só
se importam dentro das funções que os usam: o resto corre sem eles.
"""

from __future__ import annotations

import json
import math
import sqlite3
import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

SEED = 67
TEST_FRAC = 0.2
VAL_FRAC = 0.2
BOOTSTRAP_REPS = 2000


@dataclass(frozen=True)
class PastEvent:
    """Uma linha de `past_events`, com o alvo já escolhido."""

    source: str
    source_id: str
    kind: str
    category: str | None
    starts_at: str | None
    ends_at: str
    registrants: int
    target: int  # submitters, senão submissions
    prize_usd: float | None
    prize_count: int | None

    @property
    def ratio(self) -> float:
        return self.target / self.registrants

    @property
    def group(self) -> str:
        """Categoria com a fonte à frente: as categorias de fontes diferentes não se misturam."""
        return f"{self.source}/{self.category or '-'}"

    @property
    def duration_days(self) -> float | None:
        if not self.starts_at:
            return None
        d = (_ts(self.ends_at) - _ts(self.starts_at)).total_seconds() / 86400
        return d if d >= 0 else None


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def load_events(conn: sqlite3.Connection) -> list[PastEvent]:
    """Os eventos terminados com fim conhecido, por ordem do fim."""
    rows = conn.execute(
        """SELECT source, source_id, kind, category, starts_at, ends_at, registrants,
                  coalesce(submitters, submissions) AS target, prize_total, prize_currency,
                  prize_count
           FROM past_events
           WHERE ends_at IS NOT NULL AND registrants > 0
             AND coalesce(submitters, submissions) IS NOT NULL
           ORDER BY ends_at, source, source_id"""
    )
    out = []
    for r in rows:
        usd = float(r["prize_total"]) if r["prize_total"] and r["prize_currency"] == "USD" else None
        out.append(
            PastEvent(
                source=r["source"],
                source_id=r["source_id"],
                kind=r["kind"],
                category=r["category"],
                starts_at=r["starts_at"],
                ends_at=r["ends_at"],
                registrants=int(r["registrants"]),
                target=int(r["target"]),
                prize_usd=usd,
                prize_count=r["prize_count"],
            )
        )
    return out


def temporal_split(
    events: list[PastEvent], frac: float = TEST_FRAC
) -> tuple[list[PastEvent], list[PastEvent], str]:
    """(antes, depois, corte): o corte é o quantil (1 − frac) do `ends_at`."""
    if not events:
        raise ValueError("sem eventos")
    ends = sorted(e.ends_at for e in events)
    cutoff = ends[min(len(ends) - 1, int(len(ends) * (1 - frac)))]
    before = [e for e in events if e.ends_at < cutoff]
    after = [e for e in events if e.ends_at >= cutoff]
    return before, after, cutoff


# ── Métricas ────────────────────────────────────────────────────────────────


def mae(y: list[float], yhat: list[float]) -> float:
    return sum(abs(a - b) for a, b in zip(y, yhat, strict=True)) / len(y)


def relative_mae(y: list[float], yhat: list[float]) -> float:
    """Σ|erro| ÷ Σ real: a fração das submissões reais que se erra."""
    return sum(abs(a - b) for a, b in zip(y, yhat, strict=True)) / sum(y)


def bootstrap_diff(
    y: list[float],
    a: list[float],
    b: list[float],
    reps: int = BOOTSTRAP_REPS,
    seed: int = SEED,
) -> tuple[float, float, float]:
    """MAE(a) − MAE(b) e o IC 95% por bootstrap emparelhado (os mesmos eventos)."""
    import random

    n = len(y)
    ea = [abs(yi - ai) for yi, ai in zip(y, a, strict=True)]
    eb = [abs(yi - bi) for yi, bi in zip(y, b, strict=True)]
    rng = random.Random(seed)
    diffs = []
    for _ in range(reps):
        idx = [rng.randrange(n) for _ in range(n)]
        diffs.append(sum(ea[i] - eb[i] for i in idx) / n)
    diffs.sort()
    lo = diffs[int(0.025 * reps)]
    hi = diffs[min(reps - 1, int(0.975 * reps))]
    return (sum(ea) - sum(eb)) / n, lo, hi


# ── Baselines ───────────────────────────────────────────────────────────────


@dataclass
class MedianRatio:
    """Mediana da razão submissões ÷ inscritos por grupo (B1: fonte; B2: fonte e categoria).

    Um grupo que não está no treino usa a mediana da fonte e, sem ela, a global.
    """

    by_category: bool = False
    ratios: dict[str, float] = field(default_factory=dict)
    by_source: dict[str, float] = field(default_factory=dict)
    overall: float = 0.0

    def _key(self, e: PastEvent) -> str:
        return e.group if self.by_category else e.source

    def fit(self, train: list[PastEvent]) -> MedianRatio:
        groups: dict[str, list[float]] = defaultdict(list)
        sources: dict[str, list[float]] = defaultdict(list)
        for e in train:
            groups[self._key(e)].append(e.ratio)
            sources[e.source].append(e.ratio)
        self.ratios = {k: statistics.median(v) for k, v in groups.items()}
        self.by_source = {k: statistics.median(v) for k, v in sources.items()}
        self.overall = statistics.median(e.ratio for e in train)
        return self

    def ratio_for(self, e: PastEvent) -> float:
        k = self._key(e)
        if k in self.ratios:
            return self.ratios[k]
        return self.by_source.get(e.source, self.overall)

    def predict(self, events: list[PastEvent]) -> list[float]:
        return [self.ratio_for(e) * e.registrants for e in events]


# ── Atributos ───────────────────────────────────────────────────────────────


@dataclass
class Encoder:
    """Atributos numéricos e códigos das categorias, com o vocabulário do treino."""

    sources: list[str] = field(default_factory=list)
    groups: list[str] = field(default_factory=list)
    kinds: list[str] = field(default_factory=list)

    NUMERIC = ("log_registrants", "duration_days", "log_prize_usd", "prize_count")
    CATEGORICAL = ("source", "group", "kind")

    def fit(self, train: list[PastEvent]) -> Encoder:
        self.sources = sorted({e.source for e in train})
        self.groups = sorted({e.group for e in train})
        self.kinds = sorted({e.kind for e in train})
        return self

    def numeric(self, e: PastEvent) -> list[float]:
        nan = math.nan
        dur = e.duration_days
        return [
            math.log1p(e.registrants),
            dur if dur is not None else nan,
            math.log1p(e.prize_usd) if e.prize_usd is not None else nan,
            float(e.prize_count) if e.prize_count is not None else nan,
        ]

    def codes(self, e: PastEvent) -> list[int]:
        """Índices no vocabulário; −1 = não visto no treino (o LightGBM trata como em falta)."""
        return [
            _index(self.sources, e.source),
            _index(self.groups, e.group),
            _index(self.kinds, e.kind),
        ]

    def rows(self, events: list[PastEvent]) -> list[list[float]]:
        return [self.numeric(e) + [float(c) for c in self.codes(e)] for e in events]


def _index(vocab: list[str], v: str) -> int:
    try:
        return vocab.index(v)
    except ValueError:
        return -1


# ── LightGBM ────────────────────────────────────────────────────────────────


LGBM_GRID = (7, 15, 31)  # num_leaves


def _lgbm(num_leaves: int, n_estimators: int):
    import lightgbm as lgb

    return lgb.LGBMRegressor(
        objective="l1",
        n_estimators=n_estimators,
        learning_rate=0.03,
        num_leaves=num_leaves,
        min_child_samples=20,
        subsample=0.8,
        subsample_freq=1,
        colsample_bytree=0.9,
        random_state=SEED,
        deterministic=True,
        force_row_wise=True,
        n_jobs=1,
        verbose=-1,
    )


@dataclass
class LGBMRatio:
    """LightGBM sobre a razão, com perda L1 e peso = inscritos (D67)."""

    encoder: Encoder = field(default_factory=Encoder)
    model: object | None = None
    num_leaves: int = 15
    n_estimators: int = 0
    val_mae: float = math.nan

    def fit(self, train: list[PastEvent]) -> LGBMRatio:
        import numpy as np

        fit_part, val_part, _ = temporal_split(train, VAL_FRAC)
        self.encoder = Encoder().fit(fit_part)
        cat = [len(Encoder.NUMERIC) + i for i in range(len(Encoder.CATEGORICAL))]

        def xyw(evs: list[PastEvent], enc: Encoder):
            x = np.array(enc.rows(evs), dtype=float)
            y = np.array([min(e.ratio, 1.0) for e in evs])
            w = np.array([e.registrants for e in evs], dtype=float)
            return x, y, w

        x, y, w = xyw(fit_part, self.encoder)
        xv, yv, wv = xyw(val_part, self.encoder)
        best = None
        for leaves in LGBM_GRID:
            m = _lgbm(leaves, 3000)
            m.fit(
                x,
                y,
                sample_weight=w,
                eval_X=(xv,),
                eval_y=(yv,),
                eval_sample_weight=[wv],
                categorical_feature=cat,
                callbacks=[_early_stopping()],
            )
            iters = max(1, m.best_iteration_ or 3000)
            pred = np.clip(m.predict(xv, num_iteration=iters), 0, 1) * np.array(
                [e.registrants for e in val_part]
            )
            score = mae([e.target for e in val_part], pred.tolist())
            if best is None or score < best[0]:
                best = (score, leaves, iters)
        self.val_mae, self.num_leaves, self.n_estimators = best
        # Volta a treinar no treino todo, com o número de árvores da validação.
        self.encoder = Encoder().fit(train)
        x, y, w = xyw(train, self.encoder)
        self.model = _lgbm(self.num_leaves, self.n_estimators)
        self.model.fit(x, y, sample_weight=w, categorical_feature=cat)
        return self

    def predict_ratio(self, events: list[PastEvent]) -> list[float]:
        import numpy as np

        x = np.array(self.encoder.rows(events), dtype=float)
        return np.clip(self.model.predict(x), 0, 1).tolist()

    def predict(self, events: list[PastEvent]) -> list[float]:
        return [r * e.registrants for r, e in zip(self.predict_ratio(events), events, strict=True)]


def _early_stopping():
    import lightgbm as lgb

    return lgb.early_stopping(100, verbose=False)


# ── MLP (PyTorch, só informativo) ───────────────────────────────────────────


@dataclass
class MLPRatio:
    """MLP pequeno (32-16) com saída sigmoide = razão; perda L1 com peso = inscritos."""

    encoder: Encoder = field(default_factory=Encoder)
    epochs: int = 0
    val_mae: float = math.nan
    _state: dict = field(default_factory=dict)
    _net: object | None = None

    MAX_EPOCHS = 600
    PATIENCE = 40

    def _matrix(self, events: list[PastEvent]):
        import torch

        rows = []
        for e in events:
            num = self.encoder.numeric(e)
            feats = [
                num[0],
                0.0 if math.isnan(num[1]) else math.log1p(num[1]),
                1.0 if math.isnan(num[1]) else 0.0,
                0.0 if math.isnan(num[2]) else num[2],
                1.0 if math.isnan(num[2]) else 0.0,
                0.0 if math.isnan(num[3]) else num[3],
            ]
            for vocab, v in (
                (self.encoder.sources, e.source),
                (self.encoder.groups, e.group),
                (self.encoder.kinds, e.kind),
            ):
                feats += [1.0 if v == x else 0.0 for x in vocab]
            rows.append(feats)
        x = torch.tensor(rows, dtype=torch.float32)
        return (x - self._state["mu"]) / self._state["sd"]

    def _scale(self, events: list[PastEvent]) -> None:
        import torch

        self._state["mu"] = torch.zeros(1)
        self._state["sd"] = torch.ones(1)
        x = self._matrix(events)
        sd = x.std(dim=0)
        self._state["mu"] = x.mean(dim=0)
        self._state["sd"] = torch.where(sd > 0, sd, torch.ones_like(sd))

    def _train(self, train: list[PastEvent], val: list[PastEvent] | None, epochs: int):
        import torch

        torch.manual_seed(SEED)
        x = self._matrix(train)
        y = torch.tensor([min(e.ratio, 1.0) for e in train])
        w = torch.tensor([float(e.registrants) for e in train])
        net = torch.nn.Sequential(
            torch.nn.Linear(x.shape[1], 32),
            torch.nn.ReLU(),
            torch.nn.Linear(32, 16),
            torch.nn.ReLU(),
            torch.nn.Linear(16, 1),
            torch.nn.Sigmoid(),
        )
        opt = torch.optim.Adam(net.parameters(), lr=1e-2, weight_decay=1e-4)
        best = (math.inf, 0)
        for ep in range(1, epochs + 1):
            net.train()
            opt.zero_grad()
            loss = (w * (net(x).squeeze(1) - y).abs()).sum() / w.sum()
            loss.backward()
            opt.step()
            if val is not None:
                score = mae([e.target for e in val], self._predict_with(net, val))
                if score < best[0]:
                    best = (score, ep)
                elif ep - best[1] >= self.PATIENCE:
                    break
        return net, best

    def _predict_with(self, net, events: list[PastEvent]) -> list[float]:
        import torch

        net.eval()
        with torch.no_grad():
            r = net(self._matrix(events)).squeeze(1).tolist()
        return [ri * e.registrants for ri, e in zip(r, events, strict=True)]

    def fit(self, train: list[PastEvent]) -> MLPRatio:
        import torch

        torch.set_num_threads(1)
        fit_part, val_part, _ = temporal_split(train, VAL_FRAC)
        self.encoder = Encoder().fit(fit_part)
        self._scale(fit_part)
        _, (self.val_mae, self.epochs) = self._train(fit_part, val_part, self.MAX_EPOCHS)
        self.encoder = Encoder().fit(train)
        self._scale(train)
        self._net, _ = self._train(train, None, max(1, self.epochs))
        return self

    def predict(self, events: list[PastEvent]) -> list[float]:
        return self._predict_with(self._net, events)


# ── A comparação pré-registada ──────────────────────────────────────────────


@dataclass
class Row:
    name: str
    mae: float
    rel_mae: float
    by_source: dict[str, tuple[int, float, float]]  # fonte → (n, MAE, MAE relativo)


@dataclass
class Report:
    n_train: int
    n_test: int
    cutoff: str
    sources: dict[str, tuple[int, int]]  # fonte → (treino, teste)
    rows: list[Row]
    diff_vs_b1: tuple[float, float, float] | None  # LightGBM − B1, IC 95%
    diff_b2_vs_b1: tuple[float, float, float]
    diff_lgbm_vs_b2: tuple[float, float, float] | None
    gain: bool | None  # None: sem LightGBM instalado
    b1_ratios: dict[str, float]
    lgbm_params: dict[str, float] = field(default_factory=dict)
    mlp_epochs: int | None = None


def _row(name: str, test: list[PastEvent], pred: list[float]) -> Row:
    y = [float(e.target) for e in test]
    by: dict[str, tuple[int, float, float]] = {}
    for s in sorted({e.source for e in test}):
        idx = [i for i, e in enumerate(test) if e.source == s]
        ys, ps = [y[i] for i in idx], [pred[i] for i in idx]
        by[s] = (len(idx), mae(ys, ps), relative_mae(ys, ps) if sum(ys) else math.nan)
    return Row(name, mae(y, pred), relative_mae(y, pred), by)


def compare(events: list[PastEvent], *, with_ml: bool = True) -> Report:
    """Corre a comparação da D67: B1, B2, LightGBM e (informativo) MLP."""
    train, test, cutoff = temporal_split(events, TEST_FRAC)
    if not train or not test:
        raise ValueError("divisão vazia")
    y = [float(e.target) for e in test]
    b1 = MedianRatio().fit(train)
    b2 = MedianRatio(by_category=True).fit(train)
    p1, p2 = b1.predict(test), b2.predict(test)
    rows = [
        _row("B1: mediana por fonte", test, p1),
        _row("B2: mediana por fonte e categoria", test, p2),
    ]
    sources = {
        s: (sum(e.source == s for e in train), sum(e.source == s for e in test))
        for s in sorted({e.source for e in events})
    }
    rep = Report(
        n_train=len(train),
        n_test=len(test),
        cutoff=cutoff,
        sources=sources,
        rows=rows,
        diff_vs_b1=None,
        diff_b2_vs_b1=bootstrap_diff(y, p2, p1),
        diff_lgbm_vs_b2=None,
        gain=None,
        b1_ratios=dict(sorted(b1.ratios.items())),
    )
    if not with_ml:
        return rep
    try:
        lg = LGBMRatio().fit(train)
    except ImportError:
        return rep
    pl = lg.predict(test)
    rows.append(_row("LightGBM (candidato)", test, pl))
    rep.diff_vs_b1 = bootstrap_diff(y, pl, p1)
    rep.diff_lgbm_vs_b2 = bootstrap_diff(y, pl, p2)
    rep.gain = rep.rows[-1].mae < rows[0].mae and rep.diff_vs_b1[2] < 0
    rep.lgbm_params = {
        "num_leaves": lg.num_leaves,
        "n_estimators": lg.n_estimators,
        "val_mae": round(lg.val_mae, 3),
    }
    try:
        mlp = MLPRatio().fit(train)
    except ImportError:
        return rep
    rows.append(_row("MLP (informativo)", test, mlp.predict(test)))
    rep.mlp_epochs = mlp.epochs
    return rep


def format_report(rep: Report) -> str:
    lines = [
        f"Treino {rep.n_train} · teste {rep.n_test} · corte {rep.cutoff}",
        "Por fonte (treino, teste): "
        + ", ".join(f"{s} {a}/{b}" for s, (a, b) in rep.sources.items()),
        "",
        "| Modelo | MAE | MAE relativo | " + " | ".join(rep.sources) + " |",
        "|---|---|---|" + "---|" * len(rep.sources),
    ]
    for r in rep.rows:
        cells = []
        for s in rep.sources:
            n, m, rel = r.by_source.get(s, (0, math.nan, math.nan))
            cells.append(f"{m:.2f} ({rel:.0%}, n={n})" if n else "—")
        lines.append(f"| {r.name} | {r.mae:.2f} | {r.rel_mae:.1%} | " + " | ".join(cells) + " |")
    lines.append("")
    d, lo, hi = rep.diff_b2_vs_b1
    lines.append(f"B2 − B1: {d:+.2f} [IC 95% {lo:+.2f}, {hi:+.2f}]")
    if rep.diff_vs_b1 is not None:
        d, lo, hi = rep.diff_vs_b1
        lines.append(f"LightGBM − B1: {d:+.2f} [IC 95% {lo:+.2f}, {hi:+.2f}] → ganho: {rep.gain}")
    if rep.diff_lgbm_vs_b2 is not None:
        d, lo, hi = rep.diff_lgbm_vs_b2
        lines.append(f"LightGBM − B2: {d:+.2f} [IC 95% {lo:+.2f}, {hi:+.2f}]")
    if rep.lgbm_params:
        lines.append(f"LightGBM: {rep.lgbm_params}")
    if rep.mlp_epochs is not None:
        lines.append(f"MLP: {rep.mlp_epochs} épocas")
    ratios = ", ".join(f"{k} {v:.3f}" for k, v in rep.b1_ratios.items())
    lines.append(f"Razões da B1 (treino): {ratios}")
    return "\n".join(lines)


# ── Modelo exportado (para o ranking, sem LightGBM) ─────────────────────────

MODEL_PATH = Path(__file__).with_name("concurrency_model.json")
MODEL_FORMAT = "conc-v1"


def export_model(lg: LGBMRatio, events: list[PastEvent], test: dict | None = None) -> dict:
    """O LightGBM como JSON: as árvores (dump_model), o vocabulário e de onde veio.

    Só estatísticas agregadas: nenhum nome, URL nem contagem de um evento.
    """
    dump = lg.model.booster_.dump_model()
    by_source: dict[str, int] = defaultdict(int)
    for e in events:
        by_source[e.source] += 1
    ml = [e.ratio for e in events if e.kind == "ml_competition"]
    return {
        "format": MODEL_FORMAT,
        "target": "ratio = submissões ÷ inscritos (L1, peso = inscritos)",
        "trained_on": {
            "events": len(events),
            "by_source": dict(sorted(by_source.items())),
            "ends_from": min(e.ends_at for e in events),
            "ends_to": max(e.ends_at for e in events),
        },
        "params": {"num_leaves": lg.num_leaves, "n_estimators": lg.n_estimators},
        # As árvores aprendem o tamanho com hackathons; nas competições de ML com
        # leaderboard a razão é outra (D67): a mediana delas, à parte.
        "ml_ratio": round(statistics.median(ml), 4) if ml else None,
        "ml_events": len(ml),
        "test": test or {},
        "numeric": list(Encoder.NUMERIC),
        "categorical": list(Encoder.CATEGORICAL),
        "vocab": {
            "source": lg.encoder.sources,
            "group": lg.encoder.groups,
            "kind": lg.encoder.kinds,
        },
        "trees": [_slim(t["tree_structure"]) for t in dump["tree_info"]],
    }


_NODE_KEYS = (
    "split_feature",
    "threshold",
    "decision_type",
    "default_left",
    "missing_type",
    "leaf_value",
)


def _slim(node: dict) -> dict:
    """Só o que o avaliador lê (sem ganhos, contagens nem valores internos)."""
    out = {k: node[k] for k in _NODE_KEYS if k in node}
    for child in ("left_child", "right_child"):
        if child in node:
            out[child] = _slim(node[child])
    return out


@dataclass(frozen=True)
class TreeModel:
    """Avalia em Python puro as árvores exportadas (o daily e o CI não têm o LightGBM)."""

    vocab: dict[str, list[str]]
    trees: list[dict]
    meta: dict

    @classmethod
    def from_dict(cls, d: dict) -> TreeModel:
        if d.get("format") != MODEL_FORMAT:
            raise ValueError(f"formato do modelo desconhecido: {d.get('format')!r}")
        meta = {k: v for k, v in d.items() if k not in ("vocab", "trees")}
        return cls(vocab=d["vocab"], trees=d["trees"], meta=meta)

    @property
    def ml_ratio(self) -> float | None:
        """A razão mediana das competições de ML do histórico (usada à parte no rank-v3)."""
        return self.meta.get("ml_ratio")

    @classmethod
    def load(cls, path: Path = MODEL_PATH) -> TreeModel:
        return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))

    def row(self, e: PastEvent) -> list[float]:
        enc = Encoder(
            sources=self.vocab["source"], groups=self.vocab["group"], kinds=self.vocab["kind"]
        )
        return enc.rows([e])[0]

    def ratio(self, e: PastEvent) -> float:
        x = self.row(e)
        return min(1.0, max(0.0, sum(_leaf_value(t, x) for t in self.trees)))


def _leaf_value(node: dict, x: list[float]) -> float:
    """Desce uma árvore do dump_model do LightGBM, com as mesmas regras de valores em falta."""
    while "leaf_value" not in node:
        v = x[node["split_feature"]]
        if node["decision_type"] == "==":
            # Categórica: NaN ou negativo (não visto no treino) vai para a direita.
            cats = {int(c) for c in str(node["threshold"]).split("||")}
            left = not math.isnan(v) and v >= 0 and int(v) in cats
        else:
            missing = node.get("missing_type", "None")
            if math.isnan(v) and missing != "NaN":
                v = 0.0
            if (missing == "NaN" and math.isnan(v)) or (missing == "Zero" and abs(v) <= 1e-35):
                left = bool(node["default_left"])
            else:
                left = v <= node["threshold"]
        node = node["left_child"] if left else node["right_child"]
    return float(node["leaf_value"])


def feature_gain(lg: LGBMRatio) -> dict[str, float]:
    """Importância por ganho, em fração do total (do modelo treinado)."""
    names = list(Encoder.NUMERIC) + list(Encoder.CATEGORICAL)
    gains = lg.model.booster_.feature_importance(importance_type="gain")
    total = float(sum(gains)) or 1.0
    return {n: round(float(g) / total, 3) for n, g in zip(names, gains, strict=True)}
