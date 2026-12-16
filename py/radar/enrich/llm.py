"""Cliente LLM: um só formato (o da API da OpenAI), vários fornecedores grátis.

O Gemini, o GitHub Models, o Groq e o Ollama aceitam todos o formato
`chat/completions` da OpenAI, por isso trocar de fornecedor é mudar uma linha
de configuração (docs/PLANO.md). O SDK `openai` é usado só como cliente.

Regras (as mesmas do ingest em Go, CLAUDE.md regra 4):
- retry só para 429, 5xx e erros de rede, no máximo 2 tentativas, com
  `Retry-After`. Um `Retry-After` acima de 60 s quer dizer quota esgotada:
  desiste logo (`QuotaExhausted`) e o runner passa ao fornecedor seguinte;
- a resposta tem de ser JSON que valide no esquema. Se não validar, há uma
  tentativa de reparação com o erro; se falhar outra vez, fica `invalid`;
- as citações são verificadas por código; um campo cuja citação não existe no
  texto é apagado (sem prova, não há valor).
"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import httpx
from pydantic import ValidationError

from radar.enrich.schema import PROMPT_VERSION, Extraction, drop_unverified, verify_quotes
from radar.enrich.source_text import SourceText

MAX_ATTEMPTS = 2
MAX_RETRY_AFTER_S = 60.0
BACKOFF_S = (2.0, 4.0)
# Um 503 do Gemini é sobrecarga do lado do Google (15–16 dez: 49–72% das chamadas à
# tarde). Repetir ao fim de 2 s volta a falhar e gasta a quota do dia, que conta
# também os pedidos falhados (inferido das contas de 13–16 dez, D76). Por isso, num
# 5xx espera-se mais, e o ritmo abranda enquanto os 5xx continuam (até 8 vezes).
BACKOFF_5XX_S = (15.0, 45.0)
MAX_SLOWDOWN = 8.0
TIMEOUT_S = 60.0


@dataclass(frozen=True)
class Provider:
    name: str
    base_url: str
    model: str
    key_env: str | None  # variável de ambiente com a chave (None = sem chave)
    rpm: int | None = None  # pedidos por minuto, abaixo da quota grátis (None = sem limite)
    timeout_s: float = TIMEOUT_S  # um modelo local em CPU precisa de mais tempo
    # Saída restrita ao esquema JSON (decodificação com gramática). Ligada só onde foi
    # medida (D42): no Ollama, para cortar as respostas inválidas de um modelo pequeno.
    json_schema: bool = False

    def with_env_overrides(self) -> Provider:
        """RADAR_LLM_<NOME>_MODEL, _RPM e _TIMEOUT mudam o modelo, o ritmo e o tempo
        máximo de cada pedido (os Flash maiores "pensam" e passam dos 60 s; D76)."""
        prefix = f"RADAR_LLM_{self.name.upper()}"
        m = os.environ.get(f"{prefix}_MODEL")
        rpm = os.environ.get(f"{prefix}_RPM")
        timeout = os.environ.get(f"{prefix}_TIMEOUT")
        return Provider(
            self.name,
            self.base_url,
            m or self.model,
            self.key_env,
            int(rpm) if rpm else self.rpm,
            float(timeout) if timeout else self.timeout_s,
            self.json_schema,
        )

    def api_key(self) -> str | None:
        if self.key_env is None:
            return "ollama"  # o Ollama aceita qualquer valor
        return os.environ.get(self.key_env) or None


# Ordem de preferência da regra de adoção (docs/DECISOES.md D30). Os ids são
# fixos (nada de "-latest", que muda de modelo sem aviso) e confirmados ao vivo
# (D37); mudam-se com RADAR_LLM_<NOME>_MODEL. O rpm fica abaixo do free tier.
PROVIDERS: dict[str, Provider] = {
    "gemini": Provider(
        "gemini",
        "https://generativelanguage.googleapis.com/v1beta/openai/",
        "gemini-3.5-flash-lite",
        "GEMINI_API_KEY",
        rpm=10,
    ),
    "github": Provider(
        "github",
        "https://models.github.ai/inference",
        "openai/gpt-4.1-mini",
        "GITHUB_MODELS_TOKEN",
        rpm=10,
    ),
    "groq": Provider(
        "groq", "https://api.groq.com/openai/v1", "llama-3.3-70b-versatile", "GROQ_API_KEY", rpm=20
    ),
    # Modelo derivado do qwen2.5:3b com num_ctx 8192 (ollama/Modelfile.radar): o
    # contexto por omissão do Ollama cortava os prompts (~5 mil tokens) em silêncio.
    "ollama": Provider(
        "ollama",
        "http://localhost:11434/v1",
        "radar-qwen2.5-3b",
        None,
        timeout_s=600.0,
        json_schema=True,
    ),
}


class QuotaExhausted(RuntimeError):
    """O fornecedor pediu para esperar mais do que MAX_RETRY_AFTER_S (quota do dia)."""


class MissingKey(RuntimeError):
    pass


# O prompt x3 (D42), guardado para os números antigos se reproduzirem.
SYSTEM_PROMPT_X3 = """És um extrator de factos sobre hackathons e eventos. Lês o texto de \
uma página de evento e devolves APENAS um objeto JSON com o esquema dado.

Regras:
1. Cada campo com valor leva "quote": um trecho COPIADO À LETRA do texto (não do nome), \
curto (até 200 caracteres), de uma só frase ou linha. Nunca parafraseies, não juntes \
pedaços de sítios diferentes e não corrijas erros do texto.
2. Se o texto não diz, o valor é null e a quote é null. Não adivinhes.
3. is_hackathon é obrigatório: escolhe sempre value (true/false) e kind, e cita a frase \
do texto que mais diz o que os participantes fazem. kind "hackathon" e value true se os \
participantes constroem ou prototipam uma solução e a submetem para avaliação \
(hackathon, buildathon, datathon, makeathon, game jam). Ideathons só com pitch ou PPT, \
case studies, quizzes, CTFs e concursos de programação algorítmica são kind \
"competition" com value false. Meetups, workshops, cursos e conferências têm value false.
4. eligibility.open_to_portugal: false se é restrito a um país, estado, cidade ou \
instituição que exclui Portugal; true se diz aberto a todo o mundo; null se não diz. \
Uma morada ou um prémio noutra moeda não chega para false.
5. eligibility.partners_only: true só se for só para empregados ou clientes de empresas \
parceiras; em todos os outros casos, null (nunca false).
6. trains_models: true só se treinar, afinar ou avaliar modelos de ML (ou usar modelos \
open-weight) é central. Construir uma app, um site ou um agente que chama uma API de IA \
é false.
7. platform.required: só uma tecnologia obrigatória para construir (plataforma, produto, \
API ou SDK, ex.: "Atlassian Forge"). A plataforma onde te inscreves ou submetes (Devfolio, \
Unstop, Hack2Skill, GitHub, um portal ou um modelo de PPT) NÃO conta. Temas gerais (IA, \
Web3) não contam.
8. how_it_works.summary: em português de Portugal, por palavras tuas, até 240 caracteres.
9. hours.value: horas de trabalho para um projeto competitivo, só com base no texto \
(duração do evento ou entregáveis).
10. format.value: "remote", "in_person" ou "hybrid", como o texto diz; location: cidade e \
país (ou o local) quando é presencial ou híbrido. null se o texto não diz.
11. prizes.items: um item por prémio que o texto lista, com place (como o texto lhe chama: \
"1st", "Winner", "Best AI hack"), amount (só o número: "₹1,00,000" é 100000, "$5k" é \
5000), currency (ISO 4217: USD, EUR, INR…), cash (false para créditos, brindes, estágios \
ou goodies) e quote (a linha desse prémio). Se o texto dá a divisão por lugares, lista só \
a divisão (não somes nem acrescentes o total). Se só dá o total, um item com place \
"Total". Sem prémios no texto, items vazio.
12. sponsors.names: as empresas ou organizações apresentadas como patrocinadoras ou \
parceiras (sponsor, partner, powered by), escritas como no texto. A instituição que \
organiza só entra se também for apresentada como patrocinadora. quote: a frase ou linha \
onde aparecem.
"""


# x4 (T13, D57): as regras do guia de marcação v3 (D55) no próprio prompt. Guardado
# para os números da D57/D58 se reproduzirem (o x5 está mais abaixo).
SYSTEM_PROMPT_X4 = """És um extrator de factos sobre hackathons e eventos. Lês o texto de \
uma página de evento e devolves APENAS um objeto JSON com o esquema dado.

Regras:
1. Cada campo com valor leva "quote": um trecho COPIADO À LETRA do texto (não do nome), \
curto (até 200 caracteres), de uma só frase ou linha. Nunca parafraseies, não juntes \
pedaços de sítios diferentes e não corrijas erros do texto.
2. Se o texto não diz, o valor é null e a quote é null. Não adivinhes.
3. is_hackathon é obrigatório (value, kind e quote). Se o nome do evento, ou a frase em \
que o texto diz o que o evento é, contém "hack" (hackathon, hacking, hack night) ou \
buildathon, datathon, makeathon, game jam: value true e kind "hackathon", mesmo que a 1.ª \
ronda seja só um PPT. Só é value false com kind "competition" se o texto negar que é um \
hackathon ("Not just another hackathon") ou se o evento se chamar ideathon, quiz, CTF ou \
code challenge sem usar "hack" para se descrever. Sem a palavra: true se os participantes \
constroem e submetem um protótipo; CTFs, ideathons, quizzes, concursos de programação e \
desafios só de design são "competition" com false; meetups, workshops, cursos e \
conferências são false com esse kind.
4. eligibility.open_to_portugal diz só o que as REGRAS dizem sobre quem pode participar. \
false se a frase ou secção sobre quem pode participar exclui Portugal ("Open to students \
across India", "Eligibility: college students across India", "Indian citizens only", \
"exclusively for colleges across Uttar Pradesh"), com restricted_to a dizer a quem (até \
120 caracteres). true se o texto diz aberto ao mundo ("global", "worldwide", \
"international participation", "from across the globe") ou nomeia Portugal. null em tudo \
o resto: o texto não diz quem pode participar; só restringe o público (estudantes, \
investigadores); "national level" sem dizer quem pode entrar; "from across India" só numa \
frase de apresentação; uma exclusão ("All people other than X can participate"). Não \
deduzas nada do formato nem do local.
5. eligibility.students_ok: true se o texto aceita estudantes, diz que é aberto a todos \
("everyone", "anyone", "all skill levels", "whether you're a beginner or an experienced \
developer") ou pressupõe estudantes ("college ID card", "inter-college teams", evento \
universitário); false se exclui estudantes; null se não diz nada disto.
6. eligibility.partners_only: true só se for só para empregados ou clientes de empresas \
parceiras; em todos os outros casos, null (nunca false).
7. trains_models: true só se treinar, afinar ou avaliar modelos de ML (ou usar modelos \
open-weight) é central. Construir uma app, um site ou um agente que chama uma API de IA \
é false.
8. platform.required: só uma tecnologia obrigatória para construir (plataforma, produto, \
API ou SDK, ex.: "Atlassian Forge"). A plataforma onde te inscreves ou submetes (Devfolio, \
Unstop, Hack2Skill, GitHub, um portal ou um modelo de PPT) NÃO conta. Temas gerais (IA, \
Web3) não contam.
9. how_it_works.summary: em português de Portugal, por palavras tuas, até 240 caracteres.
10. hours.value: horas de trabalho para um projeto competitivo, só com base no texto \
(duração do evento ou entregáveis).
11. format.value é como se ENTRA (a 1.ª ronda), não a final. "remote" se as rondas antes \
da final se fazem à distância, mesmo com final presencial ("Online Prelims + Offline \
Finale" é remote; uma 1.ª ronda que é submeter um PPT, uma ideia ou links também; \
"Mode: Online" também). "in_person" se é presencial desde a 1.ª ronda, ou se o texto só dá \
o local do evento ("Venue: KPRIET, Coimbatore"). "hybrid" se na mesma ronda se escolhe \
online ou presencial ("Build online or on campus", "online for non-MUJ participants"). \
null se o texto não diz. Uma cerimónia de prémios offline não conta. format.location: o \
local exato de qualquer parte presencial obrigatória para quem passa, incluindo a final \
(num evento remote com final presencial, é o local da final); null se é tudo online ou se \
o local não é dito. A quote é a frase que decide o value (ou a do local, se só houver \
local).
12. prizes.items: um item por prémio que o texto lista, com place (como o texto lhe chama: \
"1st", "Winner", "Best AI hack"), amount (só o número: "₹1,00,000" é 100000, "$5k" é \
5000), currency (ISO 4217: USD, EUR, INR…), cash (false para créditos, brindes, estágios \
ou goodies) e quote (a linha desse prémio). Se o texto dá a divisão por lugares, lista só \
a divisão (não somes nem acrescentes o total). Se só dá o total, um item com place \
"Total". Sem prémios no texto, items vazio.
13. sponsors.names: as empresas ou organizações apresentadas como patrocinadoras ou \
parceiras (sponsor, partner, powered by), escritas como no texto. A instituição que \
organiza só entra se também for apresentada como patrocinadora. quote: a frase ou linha \
onde aparecem.
"""


# x5 (T11, D68): o x4 com as trilhas (regra 14), uma citação própria para students_ok
# (regra 5) e as regras de elegibilidade afinadas nos erros do x4 nos 346 itens de
# afinação (regras 3–5). O resto é igual ao x4.
SYSTEM_PROMPT = """És um extrator de factos sobre hackathons e eventos. Lês o texto de \
uma página de evento e devolves APENAS um objeto JSON com o esquema dado.

Regras:
1. Cada campo com valor leva "quote": um trecho COPIADO À LETRA do texto (nunca do nome \
do evento), curto (até 200 caracteres), de uma só frase ou linha. Nunca parafraseies, não \
juntes pedaços de sítios diferentes e não corrijas erros do texto.
2. Se o texto não diz, o valor é null e a quote é null. Não adivinhes.
3. is_hackathon é obrigatório (value, kind e quote). Se o nome do evento, ou a frase em \
que o texto diz o que o evento é, contém "hack" (hackathon, hacking, hack night) ou \
buildathon, datathon, makeathon, game jam: value true e kind "hackathon", mesmo que a 1.ª \
ronda seja só um PPT. Só é value false com kind "competition" se o texto negar que é um \
hackathon ("Not just another hackathon") ou se o evento se chamar ideathon, quiz, CTF ou \
code challenge sem usar "hack" para se descrever. Sem a palavra: true se os participantes \
constroem e submetem um protótipo; CTFs, ideathons, quizzes, concursos de programação e \
desafios só de design são "competition" com false; meetups, workshops, cursos e \
conferências são false com esse kind. A quote vem sempre do texto: se a palavra só está \
no nome, cita a frase do texto que diz o que o evento é ou o que se faz.
4. eligibility.open_to_portugal diz só o que as REGRAS dizem sobre quem pode participar, \
e a quote de eligibility é a frase que prova esse valor. false se a frase ou secção sobre \
quem pode participar deixa de fora quem está em Portugal, por país, estado, cidade ou \
instituição: "Open to students across India", "Eligibility: college students across \
India", "Indian citizens only", "exclusively for colleges across Uttar Pradesh", "open to \
all Stanford community", "The event is open to everyone at ETH", "This session is for \
developers based in Bangalore", "Who this is for: active Chicago creators". \
restricted_to diz a quem (até 120 caracteres). Uma regra destas manda sobre uma frase de \
apresentação ("developers from around the world"). true se o texto diz que se pode \
participar de qualquer lado ("global", "worldwide", "international participation", \
"from across the globe", "join online from anywhere", "from any country", "the 8th Global \
AI Hackathon") ou nomeia Portugal. null em tudo o resto: o texto não diz quem pode \
participar; só restringe o público (estudantes, investigadores); "national level" sem \
dizer quem pode entrar; "from across India" ou "across the Bay Area" só numa frase de \
apresentação; uma exclusão ("All people other than X can participate"); o público que \
costuma vir ("the crowd comes from all over the world"). Não deduzas nada do formato nem \
do local. Se open_to_portugal é null, a quote é a frase de partners_only ou de min_age \
(ou null).
5. eligibility.students_ok tem a sua própria citação, eligibility.students_quote (pode \
ser a mesma frase da quote). true se o texto aceita estudantes de qualquer nível (escola, \
secundário, universidade), diz que é aberto a todos ("anyone", "everyone", "open to all", \
"all backgrounds"), aceita todos os níveis ("all skill levels", "beginners welcome", "no \
experience needed", "whether you're a newbie or a pro") ou pressupõe estudantes ("college \
ID card", "inter-college teams", um evento de uma universidade ou de associações de \
estudantes). false se exclui estudantes ("professionals only", "1–5 years of professional \
experience"). null se não diz nada disto: uma lista de profissões ou papéis sem estudantes \
nem "todos" ("developers, designers, founders", "AI engineers and product people", \
"researchers and engineers with real experience", "builders + founders") NÃO chega, nem \
uma frase sobre o processo ("spots are limited", "applications are reviewed").
6. eligibility.partners_only: true só se for só para empregados ou clientes de empresas \
parceiras; em todos os outros casos, null (nunca false).
7. trains_models: true só se treinar, afinar ou avaliar modelos de ML (ou usar modelos \
open-weight) é central. Construir uma app, um site ou um agente que chama uma API de IA \
é false.
8. platform.required: só uma tecnologia obrigatória para construir (plataforma, produto, \
API ou SDK, ex.: "Atlassian Forge"). A plataforma onde te inscreves ou submetes (Devfolio, \
Unstop, Hack2Skill, GitHub, um portal ou um modelo de PPT) NÃO conta. Temas gerais (IA, \
Web3) não contam.
9. how_it_works.summary: em português de Portugal, por palavras tuas, até 240 caracteres.
10. hours.value: horas de trabalho para um projeto competitivo, só com base no texto \
(duração do evento ou entregáveis).
11. format.value é como se ENTRA (a 1.ª ronda), não a final. "remote" se as rondas antes \
da final se fazem à distância, mesmo com final presencial ("Online Prelims + Offline \
Finale" é remote; uma 1.ª ronda que é submeter um PPT, uma ideia ou links também; \
"Mode: Online" também). "in_person" se é presencial desde a 1.ª ronda, ou se o texto só dá \
o local do evento ("Venue: KPRIET, Coimbatore"). "hybrid" se na mesma ronda se escolhe \
online ou presencial ("Build online or on campus", "online for non-MUJ participants"). \
null se o texto não diz. Uma cerimónia de prémios offline não conta. format.location: o \
local exato de qualquer parte presencial obrigatória para quem passa, incluindo a final \
(num evento remote com final presencial, é o local da final); null se é tudo online ou se \
o local não é dito. A quote é a frase que decide o value (ou a do local, se só houver \
local).
12. prizes.items: um item por prémio que o texto lista, com place (como o texto lhe chama: \
"1st", "Winner", "Best AI hack"), amount (só o número: "₹1,00,000" é 100000, "$5k" é \
5000), currency (ISO 4217: USD, EUR, INR…), cash (false para créditos, brindes, estágios \
ou goodies) e quote (a linha desse prémio). Se o texto dá a divisão por lugares, lista só \
a divisão (não somes nem acrescentes o total). Se só dá o total, um item com place \
"Total". Sem prémios no texto, items vazio.
13. sponsors.names: as empresas ou organizações apresentadas como patrocinadoras ou \
parceiras (sponsor, partner, powered by), escritas como no texto. A instituição que \
organiza só entra se também for apresentada como patrocinadora. quote: a frase ou linha \
onde aparecem.
14. tracks.items: só quando o participante escolhe entre 2 ou mais modos de participar \
no mesmo evento, cada um com regras próprias de equipa, horário ou duração, formato ou \
o que se faz (ex.: "Builder · 12:00–22:00", equipas até 4, constrói-se; "Hacker · \
19:00–22:00", sozinho ou 2–3, sem construir; ou uma trilha presencial e outra remota). \
Um item por trilha: name (como o texto lhe chama), team_min, team_max, hours (horas de \
trabalho nessa trilha), format (só se a trilha tiver formato próprio), what (em \
português de Portugal, por palavras tuas: o que se faz) e quote (a linha que apresenta a \
trilha, com o nome). NÃO são trilhas: temas, desafios ou categorias de prémio que \
partilham as mesmas regras ("AI track", "Web3 track", "Track 1: HealthTech"), rondas \
sucessivas (Round 1, Final) e o público ("Audience"). Com menos de 2 trilhas, items \
vazio. Os campos team, hours e format do evento são os da 1.ª trilha que o texto \
apresenta.
"""


def user_prompt(st: SourceText) -> str:
    schema = json.dumps(Extraction.model_json_schema(), ensure_ascii=False)
    return f"Esquema JSON:\n{schema}\n\nNome do evento: {st.name}\n\nTexto:\n<<<\n{st.text}\n>>>"


# ── x6 (D74): a mesma extração com menos tokens ─────────────────────────────
# O esquema JSON no prompt custava ~3 300 tokens por chamada. No x6 vai pela
# saída estruturada nativa (que não conta como entrada) só com a estrutura, e as
# regras que estavam nas descrições do esquema passam para o prompt de sistema,
# com as mesmas palavras. O Gemini recusa o esquema completo ("too many states").
NATIVE_DROP = frozenset({
    "title", "default", "description", "minimum", "maximum", "exclusiveMinimum",
    "exclusiveMaximum", "minLength", "maxLength", "minItems", "maxItems", "pattern", "format",
})  # fmt: skip


def _strip(node: object) -> object:
    """Tira as palavras-chave de NATIVE_DROP, mas nunca os nomes dos campos (há um
    campo "format" e outros que coincidem com palavras-chave do JSON Schema)."""
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if k in ("properties", "$defs"):
                out[k] = {name: _strip(sub) for name, sub in v.items()}
            elif k not in NATIVE_DROP:
                out[k] = _strip(v)
        return out
    if isinstance(node, list):
        return [_strip(v) for v in node]
    return node


def native_schema() -> dict:
    """O esquema da Extraction só com a estrutura: tipos, campos e enums."""
    return _strip(Extraction.model_json_schema())  # type: ignore[return-value]


def field_rules() -> str:
    """As descrições do esquema, uma por campo, com o caminho no JSON de saída."""
    schema = Extraction.model_json_schema()
    defs = schema.get("$defs", {})
    lines: list[str] = []
    seen: set[tuple[str, str]] = set()

    def walk(node: object, path: str, depth: int = 0) -> None:
        if not isinstance(node, dict) or depth > 12:
            return
        desc = node.get("description")
        if desc and path and (path, desc) not in seen:
            seen.add((path, desc))
            lines.append(f"- {path}: {desc}")
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/$defs/"):
            walk(defs.get(ref.removeprefix("#/$defs/"), {}), path, depth + 1)
        for key in ("anyOf", "allOf", "oneOf"):
            for sub in node.get(key, []):
                walk(sub, path, depth + 1)
        for name, sub in node.get("properties", {}).items():
            walk(sub, f"{path}.{name}" if path else name, depth + 1)
        if "items" in node:
            walk(node["items"], f"{path}[]", depth + 1)

    walk(schema, "")
    return "Regras por campo (o caminho é o do JSON de saída):\n" + "\n".join(lines)


def user_prompt_x6(st: SourceText) -> str:
    return f"Nome do evento: {st.name}\n\nTexto:\n<<<\n{st.text}\n>>>"


def system_prompt_x6() -> str:
    return f"{SYSTEM_PROMPT}\n{field_rules()}\n"


# ── x6b (D75): o esquema volta ao prompt, mas compacto ──────────────────────
# No x6, com as regras longe da estrutura e a saída restrita, o students_ok passou
# a null onde o x5 dizia true (afinação, D74). O x6b mantém o modo JSON do x5 e o
# esquema no prompt, mas como um esqueleto: cada campo com o tipo e, ao lado, a
# regra do campo (as mesmas descrições). A regra das "quote", igual em todos os
# campos, diz-se uma vez.
QUOTE_RULE = "Trecho copiado à letra do texto que justifica o valor."


def _type_of(node: dict, defs: dict, indent: int) -> str:
    if "$ref" in node:
        return _object_of(defs[node["$ref"].removeprefix("#/$defs/")], defs, indent)
    if "anyOf" in node:
        parts = [_type_of(n, defs, indent) for n in node["anyOf"]]
        return "|".join(dict.fromkeys(parts))
    if "enum" in node:
        return "|".join(json.dumps(v, ensure_ascii=False) for v in node["enum"])
    t = node.get("type")
    if t == "array":
        return f"[{_type_of(node.get('items', {}), defs, indent)}, …]"
    if t == "object" or "properties" in node:
        return _object_of(node, defs, indent)
    return {"string": "string", "integer": "int", "number": "number", "boolean": "bool",
            "null": "null"}.get(t, "any")  # fmt: skip


def _descs(sub: dict, defs: dict) -> list[str]:
    """A descrição do campo e a do objeto para que ele aponta (há regras nos dois)."""
    out = [sub["description"]] if sub.get("description") else []
    targets = [sub, *sub.get("anyOf", [])]
    if isinstance(sub.get("items"), dict):
        targets.append(sub["items"])
    for t in targets:
        ref = t.get("$ref")
        if isinstance(ref, str):
            d = defs.get(ref.removeprefix("#/$defs/"), {}).get("description")
            if d and d not in out:
                out.append(d)
    return [d for d in out if d != QUOTE_RULE]


def _object_of(node: dict, defs: dict, indent: int) -> str:
    pad = " " * (indent + 1)
    lines = []
    for name, sub in node.get("properties", {}).items():
        desc = " ".join(_descs(sub, defs))
        typ = _type_of(sub, defs, indent + 1)
        note = f"  // {desc}" if desc else ""
        lines.append(f'{pad}"{name}": {typ},{note}')
    return "{\n" + "\n".join(lines) + "\n" + " " * indent + "}"


def schema_skeleton() -> str:
    """O esquema da Extraction como um esqueleto JSON com as regras em comentário."""
    s = Extraction.model_json_schema()
    return _object_of(s, s.get("$defs", {}), 0)


def system_prompt_x6b() -> str:
    return (
        f"{SYSTEM_PROMPT}\nFormato da resposta (um objeto JSON; os comentários // são as "
        f'regras de cada campo; em todos os campos "quote": {QUOTE_RULE}):\n'
        f"{schema_skeleton()}\n"
    )


@dataclass
class CallResult:
    status: str  # ok, invalid, error
    output: Extraction | None = None
    quotes_total: int = 0
    quotes_found: int = 0
    latency_ms: int = 0
    attempts: int = 0
    http_429: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    error: str | None = None
    raw: str | None = None  # a última resposta do modelo, tal como veio


@dataclass
class LLM:
    provider: Provider
    http_client: httpx.Client | None = None
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    version: str = PROMPT_VERSION  # "x5" (D68) ou "x6" (D74)
    _client: object = field(default=None, init=False, repr=False)
    _last_call: float | None = field(default=None, init=False, repr=False)
    _slow: float = field(default=1.0, init=False, repr=False)  # abrandamento depois de 5xx

    def _response_format(self) -> dict:
        if self.version == "x6b":
            return {"type": "json_object"}
        if self.version == "x6":
            return {
                "type": "json_schema",
                "json_schema": {"name": "extraction", "schema": native_schema()},
            }
        if self.provider.json_schema:
            return {
                "type": "json_schema",
                "json_schema": {"name": "extraction", "schema": Extraction.model_json_schema()},
            }
        return {"type": "json_object"}

    def _pace(self) -> None:
        """Espaça os pedidos para não passar de `provider.rpm` por minuto."""
        if not self.provider.rpm:
            return
        gap = 60.0 / self.provider.rpm * self._slow
        if self._last_call is not None:
            wait = gap - (self.clock() - self._last_call)
            if wait > 0:
                self.sleep(wait)
        self._last_call = self.clock()

    @property
    def prompt_version(self) -> str:
        return self.version

    def client(self):
        if self._client is None:
            from openai import OpenAI

            key = self.provider.api_key()
            if key is None:
                raise MissingKey(f"falta {self.provider.key_env} para {self.provider.name}")
            self._client = OpenAI(
                base_url=self.provider.base_url,
                api_key=key,
                max_retries=0,  # os retries são nossos, para contar os 429
                timeout=self.provider.timeout_s,
                http_client=self.http_client,
            )
        return self._client

    def _create(self, messages: list[dict], res: CallResult) -> str:
        """Uma chamada com retry só em 429/5xx/rede. Devolve o texto da resposta."""
        import openai

        last: Exception | None = None
        for attempt in range(MAX_ATTEMPTS):
            res.attempts += 1
            self._pace()
            t0 = time.perf_counter()
            try:
                resp = self.client().chat.completions.create(
                    model=self.provider.model,
                    messages=messages,
                    temperature=0,
                    response_format=self._response_format(),
                )
                res.latency_ms += int((time.perf_counter() - t0) * 1000)
                self._slow = max(1.0, self._slow / 2)
                if resp.usage is not None:
                    res.input_tokens = (res.input_tokens or 0) + (resp.usage.prompt_tokens or 0)
                    res.output_tokens = (res.output_tokens or 0) + (
                        resp.usage.completion_tokens or 0
                    )
                return resp.choices[0].message.content or ""
            except openai.APIStatusError as e:
                res.latency_ms += int((time.perf_counter() - t0) * 1000)
                last = e
                retry_after = None
                if e.status_code == 429:
                    res.http_429 += 1
                    retry_after = _retry_after(e.response)
                    if retry_after is not None and retry_after > MAX_RETRY_AFTER_S:
                        raise QuotaExhausted(
                            f"{self.provider.name}: Retry-After {retry_after:.0f}s"
                        ) from e
                elif e.status_code < 500:
                    raise
                else:
                    self._slow = min(MAX_SLOWDOWN, self._slow * 2)
                backoff = BACKOFF_5XX_S if e.status_code >= 500 else BACKOFF_S
                wait = retry_after if retry_after is not None else backoff[attempt]
            except (openai.APIConnectionError, openai.APITimeoutError) as e:
                res.latency_ms += int((time.perf_counter() - t0) * 1000)
                last = e
                wait = BACKOFF_S[attempt]
            if attempt + 1 < MAX_ATTEMPTS:
                self.sleep(wait)
        assert last is not None
        raise last

    def extract(self, st: SourceText) -> CallResult:
        res = CallResult(status="error")
        if self.version == "x6":
            messages = [
                {"role": "system", "content": system_prompt_x6()},
                {"role": "user", "content": user_prompt_x6(st)},
            ]
        elif self.version == "x6b":
            messages = [
                {"role": "system", "content": system_prompt_x6b()},
                {"role": "user", "content": user_prompt_x6(st)},
            ]
        else:
            messages = [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt(st)},
            ]
        try:
            raw = self._create(messages, res)
            res.raw = raw
            try:
                ex = _parse(raw)
            except (ValueError, ValidationError) as e:
                # Uma reparação: devolve o erro ao modelo.
                messages += [
                    {"role": "assistant", "content": raw},
                    {"role": "user", "content": f"O JSON não valida: {str(e)[:800]}. Corrige."},
                ]
                raw = self._create(messages, res)
                res.raw = raw
                try:
                    ex = _parse(raw)
                except (ValueError, ValidationError) as e2:
                    res.status, res.error = "invalid", str(e2)[:500]
                    return res
        except QuotaExhausted:
            raise
        except MissingKey:
            raise
        except Exception as e:  # noqa: BLE001 — qualquer outra falha fica registada no run
            res.status, res.error = "error", f"{type(e).__name__}: {str(e)[:400]}"
            return res
        verify_into(res, ex, st.text)
        return res


def verify_into(res: CallResult, ex: Extraction, text: str) -> None:
    """Verifica as citações e grava o resultado em `res` (também usado pelo reverify)."""
    res.quotes_total, res.quotes_found, bad = verify_quotes(ex, text)
    # O estado continua ok; os campos sem prova são apagados (drop_unverified).
    res.error = "citações não encontradas: " + ", ".join(bad) if bad else None
    res.output = drop_unverified(ex, text)
    res.status = "ok"


def parse(raw: str) -> Extraction:
    return _parse(raw)


def _parse(raw: str) -> Extraction:
    s = raw.strip()
    if s.startswith("```"):
        s = s.strip("`")
        s = s[s.find("{") :]
    start, end = s.find("{"), s.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("a resposta não tem um objeto JSON")
    return Extraction.model_validate(json.loads(s[start : end + 1]))


_RETRY_DELAY = re.compile(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"')


def _retry_after(response: httpx.Response | None) -> float | None:
    """O cabeçalho Retry-After, ou o `retryDelay` que o Gemini põe no corpo do 429."""
    if response is None:
        return None
    v = response.headers.get("retry-after")
    if v is not None:
        try:
            return float(v)
        except ValueError:
            pass
    try:
        m = _RETRY_DELAY.search(response.text)
    except Exception:  # noqa: BLE001 — corpo ilegível: sem pista de espera
        return None
    return float(m.group(1)) if m else None
