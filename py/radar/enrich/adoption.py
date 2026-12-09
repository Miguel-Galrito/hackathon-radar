"""O modelo adotado (e o failover), decidido pelo bake-off contra a regra D30.

Fica num ficheiro versionado (`adopted.json`), para que mudar de modelo seja
um commit com a evidência, e não uma variável perdida num ambiente.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from radar.enrich.llm import PROVIDERS, Provider

ADOPTED_PATH = Path(__file__).with_name("adopted.json")


@dataclass(frozen=True)
class Adopted:
    adopted: str | None
    failover: str | None
    prompt_version: str
    postprocess: str | None = None  # ex.: "pp1" (radar/enrich/postprocess.py, D44)

    def chain(self) -> list[Provider]:
        names = [n for n in (self.adopted, self.failover) if n]
        return [PROVIDERS[n].with_env_overrides() for n in names]

    def models(self) -> list[tuple[str, str]]:
        return [(p.name, p.model) for p in self.chain()]


def load(path: Path | None = None) -> Adopted:
    # RADAR_ADOPTED aponta para outro ficheiro: serve para pré-visualizar o ranking,
    # a página e a Sheet com um modelo ainda não adotado, sem mexer no adopted.json.
    path = path or Path(os.environ.get("RADAR_ADOPTED") or ADOPTED_PATH)
    d = json.loads(path.read_text(encoding="utf-8"))
    return Adopted(
        d.get("adopted"), d.get("failover"), d.get("prompt_version", "x1"), d.get("postprocess")
    )


def write(
    path: Path,
    adopted: str | None,
    failover: str | None,
    when: str,
    evidence: str,
    prompt_version: str | None = None,
    postprocess: str | None = None,
) -> None:
    from radar.enrich.schema import PROMPT_VERSION

    path.write_text(
        json.dumps(
            {
                "adopted": adopted,
                "failover": failover,
                "prompt_version": prompt_version or PROMPT_VERSION,
                "postprocess": postprocess,
                "decided_at": when,
                "evidence": evidence,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
