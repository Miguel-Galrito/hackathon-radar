"""Esquema da extração com LLM (Fase 3): cada campo com a sua citação.

Regra: um valor preenchido exige uma citação (`quote`), um trecho copiado à
letra do texto da fonte. A LLM não tem a última palavra: o código verifica que
a citação existe mesmo no texto (`verify_quotes`). "A LLM extrai, o código
calcula": nada de datas, prémios ou formato aqui; esses vêm dos dados
estruturados do ingest.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from radar.enrich.source_text import quote_found

PROMPT_VERSION = "x2"

EventKind = Literal[
    "hackathon", "competition", "meetup", "workshop", "course", "conference", "other"
]


class _Cited(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quote: str | None = Field(
        default=None, description="Trecho copiado à letra do texto que justifica o valor."
    )

    def _values(self) -> list[object]:
        return [v for k, v in self.__dict__.items() if k not in ("quote", "kind")]

    @model_validator(mode="after")
    def _quote_required(self):
        if any(v is not None for v in self._values()) and not (self.quote or "").strip():
            raise ValueError("um valor preenchido exige uma citação (quote)")
        return self


class IsHackathon(_Cited):
    value: bool | None = Field(
        default=None,
        description="É um hackathon ou competição em que se constrói/submete um projeto?",
    )
    kind: EventKind | None = None


class Eligibility(_Cited):
    students_ok: bool | None = Field(
        default=None, description="Um estudante universitário pode participar?"
    )
    open_to_portugal: bool | None = Field(
        default=None,
        description="Alguém a viver em Portugal pode participar? False se só para um país, "
        "estado ou instituição que exclui Portugal.",
    )
    min_age: int | None = Field(default=None, ge=0, le=99)
    partners_only: bool | None = Field(
        default=None,
        description="True só se for só para empregados ou clientes de parceiros; senão null.",
    )
    restricted_to: str | None = Field(
        default=None, max_length=120, description="A quem está restrito, em poucas palavras."
    )


class Team(_Cited):
    min: int | None = Field(default=None, ge=1, le=50)
    max: int | None = Field(default=None, ge=1, le=50)

    @model_validator(mode="after")
    def _order(self):
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("team.min > team.max")
        return self


class Platform(_Cited):
    required: str | None = Field(
        default=None,
        max_length=80,
        description="Plataforma, produto ou API obrigatória (ex.: 'Atlassian Forge').",
    )


class TrainsModels(_Cited):
    value: bool | None = Field(
        default=None,
        description="Treina, afina (fine-tune) ou avalia modelos de ML, ou usa modelos "
        "open-weight. Construir uma app ou um agente que chama uma API de IA NÃO conta.",
    )


class Travel(_Cited):
    value: bool | None = Field(
        default=None, description="Há reembolso ou apoio de viagem para os participantes?"
    )


class HowItWorks(_Cited):
    summary: str | None = Field(
        default=None,
        max_length=240,
        description="Em português, por palavras próprias: o que se entrega e como se avalia.",
    )


class Hours(_Cited):
    value: int | None = Field(
        default=None,
        ge=1,
        le=300,
        description="Horas de trabalho para um projeto competitivo (estimativa), apoiada "
        "num trecho sobre a duração ou o que se entrega.",
    )


class Extraction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_hackathon: IsHackathon = IsHackathon()
    eligibility: Eligibility = Eligibility()
    team: Team = Team()
    platform: Platform = Platform()
    trains_models: TrainsModels = TrainsModels()
    travel: Travel = Travel()
    how_it_works: HowItWorks = HowItWorks()
    hours: Hours = Hours()


FIELDS = tuple(Extraction.model_fields)


def verify_quotes(ex: Extraction, text: str) -> tuple[int, int, list[str]]:
    """(citações dadas, citações encontradas no texto, campos com citação falsa)."""
    total = found = 0
    bad = []
    for name in FIELDS:
        quote = getattr(ex, name).quote
        if not quote:
            continue
        total += 1
        if quote_found(quote, text):
            found += 1
        else:
            bad.append(name)
    return total, found, bad


def drop_unverified(ex: Extraction, text: str) -> Extraction:
    """Apaga os campos cuja citação não existe no texto: sem prova, não há valor."""
    _, _, bad = verify_quotes(ex, text)
    if not bad:
        return ex
    data = ex.model_dump()
    for name in bad:
        data[name] = {}
    return Extraction.model_validate(data)
