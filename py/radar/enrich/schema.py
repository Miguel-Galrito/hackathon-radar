"""Esquema da extração com LLM (Fase 3): cada campo com a sua citação.

Regra: um valor preenchido exige uma citação (`quote`), um trecho copiado à
letra do texto da fonte. A LLM não tem a última palavra: o código verifica que
a citação existe mesmo no texto (`verify_quotes`). "A LLM extrai, o código
calcula": a LLM lista os prémios um a um (lugar, valor, moeda) e o código soma-os;
as datas, o prémio total e os inscritos continuam a vir dos dados estruturados do
ingest. O formato e o local também são lidos no texto (x3), para as fontes que
não os dão e para comparar com as que dão.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from radar.enrich.source_text import name_found, quote_found

PROMPT_VERSION = "x4"  # x4 (D57): guia v3 no prompt; x3: D42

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
        filled = [v for v in self._values() if v is not None and v != []]
        if filled and not (self.quote or "").strip():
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


class Format(_Cited):
    value: Literal["remote", "in_person", "hybrid"] | None = Field(
        default=None, description="remote, in_person ou hybrid, tal como o texto diz."
    )
    location: str | None = Field(
        default=None, max_length=120, description="Cidade e país (ou o local), se presencial."
    )


class PrizeItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    place: str = Field(
        max_length=80, description="Como o texto chama o prémio: '1st', 'Winner', 'Best AI hack'."
    )
    amount: float = Field(ge=0, le=1e10, description="Valor numérico, sem separadores.")
    currency: str | None = Field(
        default=None,
        pattern=r"^[A-Z]{3,5}$",
        description="ISO 4217 (USD, EUR, INR…) ou o ticker de uma cripto (USDT, USDC).",
    )
    cash: bool = Field(default=True, description="False para créditos, brindes, estágios.")
    quote: str = Field(min_length=3, description="A linha do texto com este prémio.")


class Prizes(BaseModel):
    """Os prémios um a um. Não tem `quote` própria: cada item tem a sua."""

    model_config = ConfigDict(extra="forbid")
    items: list[PrizeItem] = Field(default_factory=list, max_length=40)

    @property
    def quote(self) -> None:  # para o código que percorre os campos por `quote`
        return None

    def cash_total(self) -> dict[str, float]:
        """A soma dos prémios em dinheiro, por moeda (é o código que soma, não a LLM)."""
        out: dict[str, float] = {}
        for it in self.items:
            if it.cash and it.currency:
                out[it.currency] = out.get(it.currency, 0.0) + it.amount
        return out


class Sponsors(_Cited):
    names: list[str] = Field(
        default_factory=list,
        max_length=30,
        description="Empresas ou organizações apresentadas como patrocinadoras ou parceiras.",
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
    format: Format = Format()
    prizes: Prizes = Prizes()
    sponsors: Sponsors = Sponsors()


FIELDS = tuple(Extraction.model_fields)


def verify_quotes(ex: Extraction, text: str) -> tuple[int, int, list[str]]:
    """(citações dadas, citações encontradas no texto, campos com prova falsa).

    Os prémios contam uma citação por item (`prizes[i]`). Os patrocinadores contam a
    citação e cada nome, que tem de aparecer no texto (`sponsors.names[i]`)."""
    total = found = 0
    bad = []
    for name in FIELDS:
        if name == "prizes":
            for i, it in enumerate(ex.prizes.items):
                total += 1
                if quote_found(it.quote, text):
                    found += 1
                else:
                    bad.append(f"prizes[{i}]")
            continue
        quote = getattr(ex, name).quote
        if not quote:
            continue
        total += 1
        if quote_found(quote, text):
            found += 1
        else:
            bad.append(name)
        if name == "sponsors":
            for i, n in enumerate(ex.sponsors.names):
                if not name_found(n, text):
                    bad.append(f"sponsors.names[{i}]")
    return total, found, bad


def drop_unverified(ex: Extraction, text: str) -> Extraction:
    """Apaga o que não tem prova no texto: o campo inteiro, um prémio ou um nome."""
    _, _, bad = verify_quotes(ex, text)
    if not bad:
        return ex
    data = ex.model_dump()
    bad_prizes = {int(m.group(1)) for b in bad if (m := re.fullmatch(r"prizes\[(\d+)\]", b))}
    bad_names = {
        int(m.group(1)) for b in bad if (m := re.fullmatch(r"sponsors\.names\[(\d+)\]", b))
    }
    for name in bad:
        if name in FIELDS:
            data[name] = {}
    if bad_prizes:
        data["prizes"]["items"] = [
            it for i, it in enumerate(data["prizes"]["items"]) if i not in bad_prizes
        ]
    if bad_names and data["sponsors"].get("names"):
        names = [n for i, n in enumerate(data["sponsors"]["names"]) if i not in bad_names]
        data["sponsors"] = {**data["sponsors"], "names": names} if names else {}
    return Extraction.model_validate(data)
