"""Esquema da extração com LLM (Fase 3): cada campo com a sua citação.

Regra: um valor preenchido exige uma citação (`quote`), um trecho copiado à
letra do texto da fonte. A LLM não tem a última palavra: o código verifica que
a citação existe mesmo no texto (`verify_quotes`). "A LLM extrai, o código
calcula": a LLM lista os prémios um a um (lugar, valor, moeda) e o código soma-os;
as datas, o prémio total e os inscritos continuam a vir dos dados estruturados do
ingest. O formato e o local também são lidos no texto (x3), para as fontes que
não os dão e para comparar com as que dão.

x5 (T11, D68): as trilhas (`tracks.items`, um modo de participação com regras
próprias dentro do mesmo evento) e uma citação própria para `students_ok`
(`eligibility.students_quote`), para a prova do estudante não ter de partilhar a
frase com a do Portugal.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from radar.enrich.source_text import name_found, quote_found

PROMPT_VERSION = "x5"  # x5 (D68): trilhas e students_quote; x4: D57; x3: D42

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
    # x5 (D68): a prova de students_ok. Sem ela (respostas x1–x4 e o gold), students_ok
    # apoia-se na `quote`, como antes.
    students_quote: str | None = Field(
        default=None,
        description="Trecho copiado à letra que prova students_ok (pode repetir a quote).",
    )

    def _values(self) -> list[object]:
        # students_ok tem a sua própria regra de citação (abaixo).
        return [
            v
            for k, v in self.__dict__.items()
            if k not in ("quote", "kind", "students_quote", "students_ok")
        ]

    @model_validator(mode="after")
    def _students_quote_required(self):
        has = (self.students_quote or "").strip() or (self.quote or "").strip()
        if self.students_ok is not None and not has:
            raise ValueError("students_ok exige uma citação (students_quote ou quote)")
        return self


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


class Track(BaseModel):
    """Uma trilha: um modo de participação com regras próprias (equipa, horário, formato
    ou o que se faz), à escolha do participante, dentro do mesmo evento (T11, D68).
    Ex.: no Nova AI Night, "Builder" (equipas até 4, 12:00–22:00, constrói-se) e
    "Hacker" (sozinho ou 2–3, 19:00–22:00, sem construir)."""

    model_config = ConfigDict(extra="forbid")
    name: str = Field(
        min_length=1, max_length=60, description="O nome da trilha, como o texto lhe chama."
    )
    team_min: int | None = Field(default=None, ge=1, le=50)
    team_max: int | None = Field(default=None, ge=1, le=50)
    hours: int | None = Field(
        default=None,
        ge=1,
        le=300,
        description="Horas de trabalho nesta trilha (estimativa), pelo horário ou duração.",
    )
    format: Literal["remote", "in_person", "hybrid"] | None = Field(
        default=None, description="Só se o texto der um formato próprio a esta trilha."
    )
    what: str | None = Field(
        default=None,
        max_length=160,
        description="Em português de Portugal, por palavras próprias: o que se faz nela.",
    )
    quote: str = Field(
        min_length=3, description="A linha do texto que apresenta a trilha (com o nome)."
    )

    @model_validator(mode="after")
    def _order(self):
        tmin, tmax = self.team_min, self.team_max
        if tmin is not None and tmax is not None and tmin > tmax:
            raise ValueError("track.team_min > track.team_max")
        return self


class Tracks(BaseModel):
    """As trilhas, uma a uma. Como os prémios, não tem `quote` própria: cada trilha
    tem a sua. Vazio quando o evento tem uma só forma de participar."""

    model_config = ConfigDict(extra="forbid")
    items: list[Track] = Field(default_factory=list, max_length=8)

    @property
    def quote(self) -> None:  # para o código que percorre os campos por `quote`
        return None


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
    tracks: Tracks = Tracks()


FIELDS = tuple(Extraction.model_fields)
STUDENTS_QUOTE = "eligibility.students_quote"


def verify_quotes(ex: Extraction, text: str) -> tuple[int, int, list[str]]:
    """(citações dadas, citações encontradas no texto, campos com prova falsa).

    Os prémios contam uma citação por item (`prizes[i]`). Os patrocinadores contam a
    citação e cada nome, que tem de aparecer no texto (`sponsors.names[i]`). As trilhas
    contam uma citação cada, e o nome também tem de aparecer no texto (`tracks[i]`).
    A citação de students_ok (x5) conta à parte (`eligibility.students_quote`)."""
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
        if name == "tracks":
            for i, tr in enumerate(ex.tracks.items):
                total += 1
                if quote_found(tr.quote, text):
                    found += 1
                    if not name_found(tr.name, text):
                        bad.append(f"tracks[{i}]")
                else:
                    bad.append(f"tracks[{i}]")
            continue
        if name == "eligibility" and ex.eligibility.students_quote:
            total += 1
            if quote_found(ex.eligibility.students_quote, text):
                found += 1
            else:
                bad.append(STUDENTS_QUOTE)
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
    """Apaga o que não tem prova no texto: o campo inteiro, um prémio, um nome ou uma
    trilha. Na elegibilidade, cada citação só leva o que prova: sem `students_quote`
    válida cai `students_ok`; sem `quote` válida cai o resto (e `students_ok`, se se
    apoiava nela)."""
    _, _, bad = verify_quotes(ex, text)
    if not bad:
        return ex
    data = ex.model_dump()
    bad_prizes = {int(m.group(1)) for b in bad if (m := re.fullmatch(r"prizes\[(\d+)\]", b))}
    bad_names = {
        int(m.group(1)) for b in bad if (m := re.fullmatch(r"sponsors\.names\[(\d+)\]", b))
    }
    bad_tracks = {int(m.group(1)) for b in bad if (m := re.fullmatch(r"tracks\[(\d+)\]", b))}
    el = data["eligibility"]
    if STUDENTS_QUOTE in bad:
        el["students_ok"] = el["students_quote"] = None
    for name in bad:
        if name == "eligibility" and el.get("students_quote"):
            # students_ok tem a sua própria prova: fica; o resto cai.
            data[name] = {"students_ok": el["students_ok"], "students_quote": el["students_quote"]}
        elif name in FIELDS:
            data[name] = {}
    if bad_tracks:
        data["tracks"]["items"] = [
            it for i, it in enumerate(data["tracks"]["items"]) if i not in bad_tracks
        ]
    if bad_prizes:
        data["prizes"]["items"] = [
            it for i, it in enumerate(data["prizes"]["items"]) if i not in bad_prizes
        ]
    if bad_names and data["sponsors"].get("names"):
        names = [n for i, n in enumerate(data["sponsors"]["names"]) if i not in bad_names]
        data["sponsors"] = {**data["sponsors"], "names": names} if names else {}
    return Extraction.model_validate(data)
