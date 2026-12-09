"""Ensemble de duas versões do prompt (ex.: x2 × x3) e abstenção seletiva (D49).

Nada aqui chama um modelo: compara as respostas guardadas de duas versões para os
mesmos itens. Três medidas:
1. **concordância como sinal de confiança:** por campo, a exatidão quando as duas
   versões concordam e quando discordam (concordar = a regra de "certo" do bake-off
   aplicada entre as duas);
2. **ensemble com abstenção:** onde as duas versões discordam num campo, null;
3. **seleção (risco × cobertura):** manter só os itens com confiança ≥ t e medir a
   exatidão nos que ficam.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from radar.enrich.schema import Extraction
from radar.evals.bakeoff import field_correct, wilson

Key = tuple[str, str]

# Campo do ensemble → (caminho no esquema, campo do bake-off que o mede)
ABSTAIN_PATHS: dict[str, tuple[str, str]] = {
    "open_to_portugal": ("eligibility.open_to_portugal", "eligibility.open_to_portugal"),
    "is_hackathon": ("is_hackathon.value", "is_hackathon"),
    "students_ok": ("eligibility.students_ok", "eligibility.students_ok"),
    "trains_models": ("trains_models.value", "trains_models"),
}


@dataclass
class AgreementRow:
    field: str
    agree: int
    agree_correct: int
    disagree: int
    disagree_correct: int

    @property
    def n(self) -> int:
        return self.agree + self.disagree


def agreement(
    a: dict[Key, Extraction], b: dict[Key, Extraction], gold: dict[Key, Extraction], fld: str
) -> AgreementRow:
    """Concordância de `a` e `b` em `fld`, e a exatidão de `b` (a versão atual) contra o
    gold quando concordam e quando discordam."""
    row = AgreementRow(fld, 0, 0, 0, 0)
    for k, g in gold.items():
        if k not in a or k not in b:
            continue
        ok = field_correct(fld, b[k], g)
        if field_correct(fld, a[k], b[k]):
            row.agree += 1
            row.agree_correct += ok
        else:
            row.disagree += 1
            row.disagree_correct += ok
    return row


def _get(ex: Extraction, path: str) -> object:
    top, sub = path.split(".")
    return getattr(getattr(ex, top), sub)


def abstain_on_disagreement(
    a: dict[Key, Extraction], b: dict[Key, Extraction], fields: tuple[str, ...]
) -> dict[Key, Extraction]:
    """`b` com null nos `fields` em que `a` e `b` dão valores diferentes."""
    out = {}
    for k, eb in b.items():
        ea = a.get(k)
        if ea is None:
            out[k] = eb
            continue
        data = eb.model_dump()
        for f in fields:
            path, _ = ABSTAIN_PATHS[f]
            if _get(ea, path) != _get(eb, path):
                top, sub = path.split(".")
                data[top][sub] = None
        out[k] = Extraction.model_validate(data)
    return out


@dataclass
class CurvePoint:
    threshold: int
    kept: int
    correct: int
    n: int

    @property
    def coverage(self) -> float:
        return self.kept / self.n if self.n else 0.0

    @property
    def accuracy(self) -> float:
        return self.correct / self.kept if self.kept else 0.0

    @property
    def ci(self) -> tuple[float, float]:
        return wilson(self.correct, self.kept)


def selective_curve(
    preds: dict[Key, Extraction],
    gold: dict[Key, Extraction],
    fld: str,
    confidence: Callable[[Key], int],
) -> list[CurvePoint]:
    """Para cada limiar t (do mais exigente para o menos), mantém os itens com
    confiança ≥ t e mede a exatidão neles. O último ponto é a cobertura total."""
    keys = [k for k in gold if k in preds]
    conf = {k: confidence(k) for k in keys}
    points = []
    for t in sorted(set(conf.values()), reverse=True):
        kept = [k for k in keys if conf[k] >= t]
        correct = sum(field_correct(fld, preds[k], gold[k]) for k in kept)
        points.append(CurvePoint(t, len(kept), correct, len(keys)))
    return points
