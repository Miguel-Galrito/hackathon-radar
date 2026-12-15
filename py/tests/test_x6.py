"""x6 (D74): a mesma extração do x5 com menos tokens (esquema pela saída nativa)."""

import json

from radar.enrich import llm
from radar.enrich.schema import Extraction
from radar.enrich.source_text import SourceText


def _st() -> SourceText:
    return SourceText(source="luma", source_id="e1", content_hash="h", name="Hack X",
                      text="Hackathon online aberto a todos.")  # fmt: skip


def test_native_schema_has_structure_but_no_text_or_bounds() -> None:
    s = json.dumps(llm.native_schema())
    for key in ('"description"', '"title"', '"minimum"', '"maxLength"', '"default"'):
        assert key not in s
    full, native = Extraction.model_json_schema(), llm.native_schema()
    # Os nomes dos campos ficam todos, mesmo os que coincidem com palavras-chave
    # do JSON Schema (há um campo "format").
    assert set(native["properties"]) == set(full["properties"])
    assert "format" in native["properties"]
    for name, d in full["$defs"].items():
        assert set(native["$defs"][name].get("properties", {})) == set(d.get("properties", {}))


def test_field_rules_carry_every_description() -> None:
    rules = llm.field_rules()
    descs: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, dict):
            if "description" in node:
                descs.append(node["description"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(Extraction.model_json_schema())
    for d in descs:
        assert d in rules
    assert "- eligibility.open_to_portugal:" in rules


def test_x6_messages_have_no_schema_and_use_native_output() -> None:
    x6 = llm.LLM(llm.PROVIDERS["gemini"], version="x6")
    assert x6.prompt_version == "x6"
    assert x6._response_format()["type"] == "json_schema"
    assert "Esquema JSON" not in llm.user_prompt_x6(_st())
    assert llm.system_prompt_x6().startswith(llm.SYSTEM_PROMPT)
    # o x6 envia muito menos texto fixo do que o x5 (sistema + esquema no prompt)
    x5_fixed = len(llm.SYSTEM_PROMPT) + len(
        json.dumps(Extraction.model_json_schema(), ensure_ascii=False)
    )
    assert len(llm.system_prompt_x6()) < 0.7 * x5_fixed


def test_x5_stays_the_default() -> None:
    x5 = llm.LLM(llm.PROVIDERS["gemini"])
    assert x5.prompt_version == llm.PROMPT_VERSION == "x5"
    assert x5._response_format() == {"type": "json_object"}
    assert "Esquema JSON" in llm.user_prompt(_st())


def test_extract_skips_past_or_closed_events() -> None:
    from datetime import UTC, datetime

    from radar.cli_llm import past_or_closed
    from tests.conftest import make_item

    now = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
    items = [
        make_item("aberto", ends_at="2027-01-31T23:00:00Z"),
        make_item("acabou", ends_at="2026-12-10T10:00:00Z"),
        make_item("fechou", ends_at="2027-02-01T10:00:00Z", registration_deadline="2026-12-14"),
        make_item("sem-datas", ends_at=None),
    ]
    assert past_or_closed(items, now) == {("devfolio", "acabou"), ("devfolio", "fechou")}


def test_x6b_skeleton_keeps_every_rule_and_field() -> None:
    sk = llm.schema_skeleton()
    descs: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, dict):
            if "description" in node:
                descs.append(node["description"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(Extraction.model_json_schema())
    for d in descs:
        assert d in sk or d == llm.QUOTE_RULE, d
    assert llm.QUOTE_RULE in llm.system_prompt_x6b()
    for name in Extraction.model_json_schema()["properties"]:
        assert f'"{name}":' in sk
    x6b = llm.LLM(llm.PROVIDERS["gemini"], version="x6b")
    assert x6b._response_format() == {"type": "json_object"}
    assert len(llm.system_prompt_x6b()) < 0.65 * (
        len(llm.SYSTEM_PROMPT) + len(json.dumps(Extraction.model_json_schema(), ensure_ascii=False))
    )
