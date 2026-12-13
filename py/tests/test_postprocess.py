"""Camada determinística pp1 (D44): um teste por regra, nos dois sentidos."""

import json

import pytest

from radar.enrich import adoption, postprocess
from radar.enrich.schema import Extraction
from radar.evals import bakeoff
from tests.conftest import make_item


def ex(**kw) -> Extraction:
    return Extraction.model_validate(kw)


def run(e: Extraction, item=None, text=None, rule: str | None = None):
    rules = (rule,) if rule else postprocess.RULES
    return postprocess.apply(e, item, text, rules)


def elig(value: bool, quote: str) -> Extraction:
    return ex(eligibility={"open_to_portugal": value, "quote": quote})


# ── partners_false_to_null ───────────────────────────────────────────────────


def test_partners_false_becomes_null() -> None:
    out, ch = run(ex(eligibility={"partners_only": False, "quote": "x"}))
    assert out.eligibility.partners_only is None
    assert [c.rule for c in ch] == ["partners_false_to_null"]
    out, ch = run(ex(eligibility={"partners_only": True, "quote": "x"}))
    assert out.eligibility.partners_only is True and not ch


# ── open_to_portugal = false precisa de elegibilidade + lugar ────────────────


@pytest.mark.parametrize(
    "quote",
    [
        "Open to all developers and students across India.",
        "This State Round is exclusively for students studying in colleges across Bihar.",
        "GENISYS welcomes students and innovators from across India.",
        "Participants from colleges and institutions across India are welcome.",
    ],
)
def test_false_with_eligibility_and_place_is_kept(quote: str) -> None:
    out, ch = run(elig(False, quote), rule="open_pt_false_needs_place")
    assert out.eligibility.open_to_portugal is False and not ch


@pytest.mark.parametrize(
    "quote",
    [
        # descreve quem costuma vir, não diz quem pode participar
        "It brings together innovators from across India to build solutions.",
        "India's Largest Student-Driven Hackathon",
        "TAURAS is a national-level algorithmic trading hackathon.",
        # diz quem pode participar, mas não nomeia nenhum lugar
        "Students enrolled at recognised colleges and universities are welcome to participate.",
    ],
)
def test_false_without_eligibility_or_place_abstains(quote: str) -> None:
    out, ch = run(elig(False, quote), rule="open_pt_false_needs_place")
    assert out.eligibility.open_to_portugal is None
    assert ch[0].before is False and ch[0].after is None


def test_false_accepts_an_eligibility_heading_right_before_the_quote() -> None:
    quote = "2nd, 3rd & 4th year college students from recognised institutions across India."
    text = f"Prizes worth ₹1,00,000.\nWho can participate?\n{quote}\nRegister now."
    out, _ = run(elig(False, quote), text=text, rule="open_pt_false_needs_place")
    assert out.eligibility.open_to_portugal is False
    far = f"Who can participate?\n{'x' * 200}\n{quote}"
    out, _ = run(elig(False, quote), text=far, rule="open_pt_false_needs_place")
    assert out.eligibility.open_to_portugal is None  # o cabeçalho tem de estar perto


# ── open_to_portugal = true precisa de abertura geográfica ───────────────────


@pytest.mark.parametrize(
    "quote",
    [
        "Open worldwide.",
        "Participants from Outside India: Allowed",
        "uniting developers and creatives from across the globe",
        "Aberto a estudantes de universidades portuguesas.",
    ],
)
def test_true_with_world_or_portugal_eligibility_is_kept(quote: str) -> None:
    out, ch = run(elig(True, quote), rule="open_pt_true_needs_world")
    assert out.eligibility.open_to_portugal is True and not ch


@pytest.mark.parametrize(
    "quote",
    [
        "The event will be held at IDEA Spaces, Lisbon, pt.",
        "O TecStorm é o maior evento universitário de tecnologia em Portugal",
        "Students, freshers and everyone interested in design can participate.",
    ],
)
def test_true_from_an_address_or_audience_abstains(quote: str) -> None:
    out, _ = run(elig(True, quote), rule="open_pt_true_needs_world")
    assert out.eligibility.open_to_portugal is None


# ── timeboxed_hackathon ──────────────────────────────────────────────────────


def test_n_hour_hackathon_is_a_hackathon() -> None:
    q = "A 24-hour national-level online hackathon organized by PatronuX"
    e = ex(is_hackathon={"value": False, "kind": "competition", "quote": q})
    out, _ = run(e, rule="timeboxed_hackathon")
    assert (out.is_hackathon.value, out.is_hackathon.kind) == (True, "hackathon")


@pytest.mark.parametrize(
    ("kind", "quote"),
    [
        ("competition", "A 24-hour hackathon where teams submit a PPT pitch"),  # é PPT
        ("meetup", "A 3-hour hackathon meetup for the community"),  # o tipo manda
        ("competition", "Participants navigate through 30 levels of clues"),  # sem duração
    ],
)
def test_timeboxed_rule_leaves_competitions_alone(kind: str, quote: str) -> None:
    e = ex(is_hackathon={"value": False, "kind": kind, "quote": quote})
    out, ch = run(e, rule="timeboxed_hackathon")
    assert out.is_hackathon.value is False and not ch


# ── team_up_to_has_no_min ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("quote", "expected_min"),
    [
        ("Team Size: Up to 4 members", None),
        ("Join a team of up to 4 and take on a challenge from one of our partners", None),
        ("Solo or teams of up to four.", 1),
        ("Participants can join individually or in teams of up to 2 members.", 1),
        ("Team size: 1-4 members", 1),
    ],
)
def test_up_to_n_does_not_invent_a_minimum(quote: str, expected_min) -> None:
    out, _ = run(ex(team={"min": 1, "max": 4, "quote": quote}), rule="team_up_to_has_no_min")
    assert out.team.min == expected_min and out.team.max == 4


# ── Horas ────────────────────────────────────────────────────────────────────


def _hours(value: int, quote: str = "Over two days, teams will build") -> Extraction:
    return ex(hours={"value": value, "quote": quote})


def test_hours_above_twice_the_in_person_span_are_calendar() -> None:
    it = make_item("a", format="in_person", starts_at="2026-12-26T01:00:00Z",
                   ends_at="2026-12-27T01:00:00Z")  # fmt: skip
    out, _ = run(_hours(48), it, rule="hours_within_event_span")
    assert out.hours.value == 24
    out, _ = run(_hours(36), it, rule="hours_within_event_span")
    assert out.hours.value == 36  # abaixo de 2× a duração: fica


def test_hours_span_rule_trusts_an_explicit_duration_and_needs_dates() -> None:
    it = make_item("a", format="in_person", starts_at="2026-12-26T01:00:00Z",
                   ends_at="2026-12-26T13:00:00Z")  # fmt: skip
    out, _ = run(_hours(36, "a 36-hour hackathon"), it, rule="hours_within_event_span")
    assert out.hours.value == 36  # o texto diz 36 horas: manda mais do que as datas
    remote = make_item("b", format="remote", starts_at="2026-12-26", ends_at="2026-12-26")
    out, _ = run(_hours(48), remote, rule="hours_within_event_span")
    assert out.hours.value == 48
    out, _ = run(_hours(48), None, rule="hours_within_event_span")
    assert out.hours.value == 48


def test_hours_above_72_are_a_calendar_window() -> None:
    out, _ = run(_hours(240, "Build Phase, 10–20 March"), rule="hours_calendar_cap")
    assert out.hours.value == postprocess.HOURS_EFFORT_CAP == 48
    out, ch = run(_hours(72), rule="hours_calendar_cap")
    assert out.hours.value == 72 and not ch


# ── A camada inteira ─────────────────────────────────────────────────────────


def test_apply_all_keeps_quotes_and_logs_every_change() -> None:
    e = ex(
        eligibility={"open_to_portugal": False, "partners_only": False, "quote": "India's Largest"},
        team={"min": 1, "max": 4, "quote": "Up to 4 members"},
    )
    out, log = postprocess.apply_all({("s", "1"): e}, {})
    new = out[("s", "1")]
    assert new.eligibility.quote == "India's Largest" and new.team.quote == "Up to 4 members"
    assert sorted(c.rule for _, c in log) == [
        "open_pt_false_needs_place_v2", "partners_false_to_null", "team_up_to_has_no_min",
    ]  # fmt: skip
    again, log2 = postprocess.apply_all(out, {})
    assert again == out and not log2  # idempotente: 2.ª passagem não muda nada


def test_rules_list_matches_the_version() -> None:
    """Mudar as regras obriga a uma versão nova; as antigas não mudam (D44, D45, D51)."""
    assert postprocess.PP_VERSION == "pp9"
    assert postprocess.RULESETS["pp5"] == postprocess.RULESETS["pp2"] + (
        "format_offline_final_in_person",
        "open_pt_online_unrestricted",
    )
    assert postprocess.RULESETS["pp1"] == (
        "partners_false_to_null",
        "timeboxed_hackathon",
        "open_pt_false_needs_place",
        "open_pt_true_needs_world",
        "team_up_to_has_no_min",
        "hours_within_event_span",
        "hours_calendar_cap",
    )
    assert postprocess.RULESETS["pp2"] == postprocess.RULESETS["pp1"] + (
        "sponsors_drop_ingest_organizer",
        "sponsors_drop_text_organizer",
        "sponsors_name_variant",
    )
    assert postprocess.RULESETS["pp9"] == postprocess.RULES


# ── Patrocinadores (pp2) ─────────────────────────────────────────────────────


def spons(*names: str) -> Extraction:
    return ex(sponsors={"names": list(names), "quote": "x"})


@pytest.mark.parametrize(
    ("name", "organizers", "dropped"),
    [
        ("Kairos Creative", ("Kairos Creative",), True),
        (
            "IIIT Bhubaneswar",
            ("International Institute of Information Technology (IIIT), Bhubaneswar",),
            True,
        ),
        (
            "Dr. Vishwanath Karad MIT World Peace University",
            ("MIT World Peace University, Pune, Maharashtra",),
            True,
        ),
        ("Google", ("Google Developer Groups",), False),  # 1 palavra em comum não chega
        ("ElevenLabs", ("Vellore Institute of Technology (VIT), Chennai",), False),
    ],
)
def test_sponsor_that_is_an_ingest_organizer_is_dropped(name, organizers, dropped) -> None:
    it = make_item("a", organizers=organizers)
    out, _ = run(spons(name, "ISAAC"), it, rule="sponsors_drop_ingest_organizer")
    assert out.sponsors.names == (["ISAAC"] if dropped else [name, "ISAAC"])


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("Diversion 2k27, the annual hackathon organized by the IEM-ACM Student Chapter.", []),
        # "jointly organised by A and B": os dois organizam
        (
            "A 24-hour hackathon jointly organised by IEEE SSCS VIT Chennai and the "
            "IEM-ACM Student Chapter. Sponsored by ElevenLabs.",
            ["ElevenLabs"],
        ),  # fmt: skip
        # organiza mas também é apresentado como parceiro: fica
        (
            "Organized by IEM-ACM Student Chapter. Community partner: IEM-ACM Student Chapter.",
            ["IEM-ACM Student Chapter"],
        ),  # fmt: skip
        # "organized by" noutra frase não conta
        (
            "The event is organized by the college. IEM-ACM Student Chapter runs the help desk.",
            ["IEM-ACM Student Chapter"],
        ),  # fmt: skip
    ],
)
def test_sponsor_presented_as_organizer_in_text_is_dropped(text: str, kept: list[str]) -> None:
    names = [n for n in ("IEEE SSCS VIT Chennai", "IEM-ACM Student Chapter", "ElevenLabs")
             if n in text]  # fmt: skip
    out, _ = run(spons(*names), text=text, rule="sponsors_drop_text_organizer")
    assert [n for n in out.sponsors.names if n in kept] == kept
    assert set(out.sponsors.names) == set(kept) | (set(names) - {
        "IEEE SSCS VIT Chennai", "IEM-ACM Student Chapter"})  # fmt: skip


def test_sponsor_name_variants_are_normalized() -> None:
    out, _ = run(
        spons("Major League Hacking (MLH)", "DeepSkyWest, USA", "IEEE (STB 61121)", "ISAAC"),
        rule="sponsors_name_variant",
    )
    assert out.sponsors.names == ["Major League Hacking", "DeepSkyWest", "IEEE", "ISAAC"]
    out, _ = run(spons("MLH", "MLH (MLH)"), rule="sponsors_name_variant")
    assert out.sponsors.names == ["MLH"]  # sem duplicados


def test_sponsor_rules_need_their_inputs() -> None:
    e = spons("Kairos Creative")
    assert run(e, None, None)[0] == e  # sem item nem texto, nada muda


# ── Bake-off e adoção ────────────────────────────────────────────────────────


def test_abstention_counts_coverage_and_precision() -> None:
    g = {("s", "1"): elig(False, "x"), ("s", "2"): ex(), ("s", "3"): elig(True, "x")}
    p = {("s", "1"): elig(False, "x"), ("s", "2"): elig(True, "x"), ("s", "3"): ex()}
    a = bakeoff.score("m", p, g).abstention["eligibility.open_to_portugal"]
    assert (a.n, a.decided, a.correct_when_decided) == (3, 2, 1)
    assert a.coverage == pytest.approx(2 / 3) and a.precision == pytest.approx(0.5)


def test_adopt_treats_a_layer_variant_as_its_provider() -> None:
    v = bakeoff.Verdict
    assert bakeoff.adopt([v("gemini", False, ["x"]), v("gemini+pp1", True, [])]) == (
        "gemini+pp1",
        None,
    )
    both = [v("gemini", True, []), v("gemini+pp1", True, []), v("github+pp1", True, [])]
    assert bakeoff.adopt(both) == ("gemini", "github+pp1")


def test_adopted_file_carries_the_layer(tmp_path) -> None:
    path = tmp_path / "adopted.json"
    adoption.write(path, "gemini", None, "2026-12-09", "x", prompt_version="x2",
                   postprocess="pp1")  # fmt: skip
    a = adoption.load(path)
    assert (a.adopted, a.prompt_version, a.postprocess) == ("gemini", "x2", "pp1")
    path.write_text(json.dumps({"adopted": None, "prompt_version": "x1"}), encoding="utf-8")
    assert adoption.load(path).postprocess is None  # ficheiros antigos continuam a ler-se


# ── trains_models (pp3, D47) ─────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("quote", "kept"),
    [
        ("Open-source libraries, frameworks, APIs and AI tools are allowed.", False),
        ("The event focuses on emerging technologies, including AI and ML.", False),
        ("Build an application using machine learning, NLP or computer vision.", True),
        ("Design a complete mobile application with a smooth user experience.", True),
    ],
)
def test_trains_false_needs_a_deliverable(quote: str, kept: bool) -> None:
    e = ex(trains_models={"value": False, "quote": quote})
    out, _ = postprocess.apply(e, rules=("trains_false_needs_deliverable",))
    assert out.trains_models.value is (False if kept else None)


def test_pp3_is_not_the_default() -> None:
    """A pp3 não foi medida no teste (D47): fica disponível, mas não por omissão."""
    assert postprocess.RULESETS["pp3"] == postprocess.RULESETS["pp2"] + (
        "trains_false_needs_deliverable",
    )
    assert "trains_false_needs_deliverable" not in postprocess.RULES
    e = ex(trains_models={"value": True, "quote": "focuses on AI"})
    assert postprocess.apply(e, rules=postprocess.RULESETS["pp3"])[0] == e  # true não muda


# ── pp4 (D49) ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("quote", "expected"),
    [
        ("All people other than from NIT Trichy can participate.", None),
        ("Open to everyone except students from IIT Bombay.", None),
        # a exclusão não apaga a restrição que fica fora dela
        ("Open to all students across India except those from the host college.", False),
        ("Open to all developers and students across India.", False),
    ],
)
def test_exclusion_does_not_prove_a_restriction(quote: str, expected) -> None:
    out, _ = postprocess.apply(elig(False, quote), rules=("open_pt_false_not_exclusion",))
    assert out.eligibility.open_to_portugal is expected


@pytest.mark.parametrize(
    ("quote", "expected"),
    [
        ("The top 10 teams build their projects or prototypes and demonstrate them.", None),
        ("Teams develop a working prototype in 24 hours.", None),
        ("Participants will navigate through 30 levels of clues.", False),  # CTF
        ("Your challenge is to design a mobile application.", False),  # design ≠ construir
        ("Build your idea and pitch it in a PPT round.", False),  # é PPT
        ("Participants hack a vulnerable chatbot.", False),
    ],
)
def test_competition_that_builds_abstains(quote: str, expected) -> None:
    e = ex(is_hackathon={"value": False, "kind": "competition", "quote": quote})
    out, _ = postprocess.apply(e, rules=("competition_that_builds_abstains",))
    assert out.is_hackathon.value is expected
    assert out.is_hackathon.kind == "competition"  # abster, não passar a hackathon


def test_competition_rule_leaves_meetups_and_true_alone() -> None:
    q = "Teams build an AI app together."
    for e in (
        ex(is_hackathon={"value": False, "kind": "meetup", "quote": q}),
        ex(is_hackathon={"value": True, "kind": "hackathon", "quote": q}),
    ):
        assert postprocess.apply(e, rules=("competition_that_builds_abstains",))[0] == e


def test_pp4_is_not_the_default() -> None:
    assert postprocess.RULESETS["pp4"][-2:] == (
        "open_pt_false_not_exclusion",
        "competition_that_builds_abstains",
    )
    assert postprocess.PP_VERSION == "pp9"  # a pp4 não entrou; a pp9 parte da pp8 (D68)


# ── pp5 (D51): convenções do Miguel para o formato e Portugal ─────────────────

FINAL_TEXT = "Round 1 is online. Round 2: 24-Hour Offline Finale on Campus at VIT Chennai."


def test_hybrid_with_offline_final_is_in_person() -> None:
    e = ex(format={"value": "hybrid", "location": "Chennai", "quote": "Round 1 is online"})
    out, ch = run(e, text=FINAL_TEXT, rule="format_offline_final_in_person")
    assert out.format.value == "in_person"
    assert "Offline Finale" in out.format.quote and [c.field for c in ch][0] == "format.value"


@pytest.mark.parametrize(
    "text",
    [
        "Round 1 online. Hybrid Finale at AIT Pune.",
        "The final round will be conducted in a hybrid format (online and offline).",
        "Strictly offline on-campus for MUJ participants; online for non-MUJ participants.",
        "Kickoff online. Build online for 7 days.",  # sem final presencial
    ],
)
def test_hybrid_stays_when_final_can_be_online(text: str) -> None:
    e = ex(format={"value": "hybrid", "location": "x", "quote": "x"})
    out, ch = run(e, text=text, rule="format_offline_final_in_person")
    assert out.format.value == "hybrid" and not ch


def test_online_and_unrestricted_is_open_to_portugal() -> None:
    e = ex(
        format={"value": "remote", "quote": "Over 36 hours online"},
        eligibility={
            "restricted_to": "PhD scholars and advanced students",
            "quote": "PhD scholars",
        },
    )
    out, _ = run(e, rule="open_pt_online_unrestricted")
    assert out.eligibility.open_to_portugal is True
    # Sem formato na LLM, vale o do ingest; a citação passa a ser a do formato se faltar.
    e = ex(eligibility={"students_ok": True, "quote": "Students are welcome"})
    out, _ = run(e, item=make_item("1", format="remote"), rule="open_pt_online_unrestricted")
    assert out.eligibility.open_to_portugal is True


@pytest.mark.parametrize(
    "kw",
    [
        {"format": {"value": "in_person", "quote": "Venue: Pune"}},
        {"format": {"value": "remote", "quote": "online"},
         "eligibility": {"restricted_to": "Students across India", "quote": "across India"}},
        {"format": {"value": "remote", "quote": "online"},
         "eligibility": {"open_to_portugal": False, "quote": "Only citizens of India"}},
    ],
)  # fmt: skip
def test_portugal_not_set_when_in_person_or_place_restricted(kw) -> None:
    out, _ = run(ex(**kw), rule="open_pt_online_unrestricted")
    assert out.eligibility.open_to_portugal is not True


# ── pp6 (D55): format = como se entra ─────────────────────────────────────────


def test_online_prelims_with_offline_final_is_remote() -> None:
    text = (
        "Round 1: Online Idea Screening. Round 2: 24-Hour Offline Finale on Campus at VIT Chennai."
    )
    e = ex(format={"value": "hybrid", "location": "VIT Chennai", "quote": "Round 1"})
    out, _ = run(e, text=text, rule="format_entry_round_remote")
    assert out.format.value == "remote" and out.format.location == "VIT Chennai"
    assert "Online Idea Screening" in out.format.quote


def test_fully_in_person_stays() -> None:
    text = "A 24-hour offline hackathon on campus. The grand finale is held at the auditorium."
    e = ex(format={"value": "in_person", "location": "x", "quote": "x"})
    out, ch = run(e, text=text, rule="format_entry_round_remote")
    assert out.format.value == "in_person" and not ch


def test_format_from_platform_when_text_is_silent() -> None:
    e = ex(is_hackathon={"value": True, "kind": "hackathon", "quote": "A national hackathon"})
    out, _ = run(e, item=make_item("1", format="remote"), rule="format_from_platform")
    assert out.format.value == "remote" and out.format.quote == "A national hackathon"
    out, ch = run(e, item=make_item("1", format="hybrid"), rule="format_from_platform")
    assert out.format.value is None and not ch


# ── pp7 (D55): convenções do guia v3 ───────────────────────────────────────────


def test_mode_online_before_offline_final_is_remote() -> None:
    text = (
        "Mode: Online\n"
        "The top 12 teams will be invited to LNCT, Bhopal, for a one-day offline finale."
    )
    e = ex(format={"value": "hybrid", "location": "Bhopal", "quote": "x"})
    out, _ = run(e, text=text, rule="format_entry_round_remote_v2")
    assert out.format.value == "remote" and out.format.quote == "Mode: Online"


def test_students_implied_by_all_levels() -> None:
    text = "Whether you are just a beginner, or a seasoned developer, join us."
    out, _ = run(ex(), text=text, rule="students_ok_implied")
    assert out.eligibility.students_ok is True and "beginner" in out.eligibility.quote
    out, ch = run(ex(), text="A 24-hour hackathon in Pune.", rule="students_ok_implied")
    assert out.eligibility.students_ok is None and not ch


def test_hack_in_name_unless_negated() -> None:
    e = ex(is_hackathon={"value": False, "kind": "competition", "quote": "hack a chatbot"})
    out, _ = run(
        e, item=make_item("1", name="AI Hacking Lisbon"), text="hack a chatbot", rule="hack_in_name"
    )
    assert out.is_hackathon.value is True and out.is_hackathon.kind == "hackathon"
    neg = "Not just another hackathon: no teams."
    out, ch = run(e, item=make_item("2", name="HackX Open"), text=neg, rule="hack_in_name")
    assert out.is_hackathon.value is False and not ch


# ── pp8 (D57): x4 cita o nome e a citação cai ─────────────────────────────────


def test_hack_in_name_fills_null_with_a_text_quote() -> None:
    text = "Rounds and timeline.\nRewards: 100+ recipients across the hackathon."
    out, _ = run(ex(), item=make_item("1", name="CodePulse 48 - National Hackathon"), text=text,
                 rule="hack_in_name_fills_null")  # fmt: skip
    assert out.is_hackathon.value is True and out.is_hackathon.kind == "hackathon"
    assert out.is_hackathon.quote == "Rewards: 100+ recipients across the hackathon"
    # Sem "hack" no nome, ou com o texto a negar, não muda.
    out, ch = run(ex(), item=make_item("2", name="Design Sprint"), text=text,
                  rule="hack_in_name_fills_null")  # fmt: skip
    assert out.is_hackathon.value is None and not ch


def test_pp8_drops_students_implied_and_keeps_format_rules() -> None:
    r = postprocess.RULESETS["pp8"]
    assert "students_ok_implied" not in r and "open_pt_online_unrestricted" not in r
    assert {"format_from_platform", "format_entry_round_remote_v2", "hack_in_name"} <= set(r)


# ── pp9 (D68): para o x5 ──────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "quote",
    [
        "open to all Stanford community.",
        "The event is open to everyone at ETH.",
        "Participation: Open to all Jimma University students",
        "This session is for developers based in Bangalore.",
        "Any high school student in the Bay Area, ages 13 to 18.",
        "Open to students across India.",  # o que a v1 já aceitava continua
    ],
)
def test_false_v2_accepts_institutions_and_cities(quote: str) -> None:
    out, ch = run(elig(False, quote), rule="open_pt_false_needs_place_v2")
    assert out.eligibility.open_to_portugal is False and not ch


@pytest.mark.parametrize(
    "quote",
    [
        "Open to All students.",  # maiúscula genérica, não é uma instituição
        "Open to Undergraduate and Postgraduate students.",
        "Telos Hacks is a hackathon for high school students across the Bay Area.",  # apresentação
        "Participants from across India",  # sem frase de elegibilidade
    ],
)
def test_false_v2_still_needs_cue_and_place(quote: str) -> None:
    out, _ = run(elig(False, quote), rule="open_pt_false_needs_place_v2")
    assert out.eligibility.open_to_portugal is None


@pytest.mark.parametrize(
    ("sq", "kept"),
    [
        ("Developers, designers, founders and builders.", False),
        ("Robotics researchers, engineers and builders with real experience.", False),
        ("Spots are limited, and all builder applications are subject to approval.", False),
        ("Open to students from colleges across India.", True),
        ("Anyone curious about AI is welcome.", True),
        ("All skill levels are welcome. No coding experience is required.", True),
        ("Whether you're a newbie or a pro, come build.", True),
        ("Whether you're a first-time hacker or an experienced developer.", True),
        ("Whether this is your first hackathon or you've built projects before.", True),
        ("150 seats for high schoolers, researchers, and solo builders.", True),
        ("I'm not technical. Can I come? Yes.", True),
        ("for all to come!", True),
        ("Whether you're an experienced game developer or creating your very first game.", True),
        ("Tous les étudiants intéressés.", True),
        ("IT領域（エンジニアやデザイナー、学生）", True),
    ],
)
def test_students_true_needs_cue(sq: str, kept: bool) -> None:
    e = ex(eligibility={"students_ok": True, "students_quote": sq})
    out, _ = run(e, rule="students_true_needs_cue")
    assert out.eligibility.students_ok is (True if kept else None)


def test_students_cue_prefers_students_quote_over_quote() -> None:
    e = ex(eligibility={"students_ok": True, "open_to_portugal": True, "quote": "Open worldwide.",
                        "students_quote": "Undergraduate and postgraduate students."})  # fmt: skip
    out, ch = run(e, rule="students_true_needs_cue")
    assert out.eligibility.students_ok is True and not ch
    # Sem students_quote (x4), olha para a quote partilhada.
    e = ex(eligibility={"students_ok": True, "quote": "Open worldwide."})
    out, _ = run(e, rule="students_true_needs_cue")
    assert out.eligibility.students_ok is None


def test_hack_in_name_v2_counts_buildathon_and_game_jam() -> None:
    e = ex(is_hackathon={"value": False, "kind": "workshop", "quote": "A Simple Bubble Workshop"})
    item = make_item("1", name="Bubble Buildathon")
    out, _ = run(e, item=item, text="A Simple Bubble Workshop", rule="hack_in_name_v2")
    assert out.is_hackathon.value is True and out.is_hackathon.kind == "hackathon"
    out, _ = run(e, item=item, text="A Simple Bubble Workshop", rule="hack_in_name")
    assert out.is_hackathon.value is False  # a v1 só via "hack"
    text = "Hack Session (Day 1)\nBuild with friends."
    out, _ = run(ex(), item=make_item("2", name="WTC BUILDATHON"), text=text,
                 rule="hack_in_name_fills_null_v2")  # fmt: skip
    assert out.is_hackathon.value is True and out.is_hackathon.quote == "Hack Session (Day 1)"


def _tracks(*ts: dict) -> Extraction:
    return ex(tracks={"items": [{"quote": f"{t['name']} line", **t} for t in ts]})


def test_tracks_need_two_with_different_rules() -> None:
    builder = {"name": "Builder", "team_max": 4, "hours": 10}
    hacker = {"name": "Hacker", "team_min": 1, "team_max": 3, "hours": 3}
    out, ch = run(_tracks(builder, hacker), rule="tracks_need_distinct_rules")
    assert [t.name for t in out.tracks.items] == ["Builder", "Hacker"] and not ch
    # O público sai; sobra uma trilha, e uma só não é trilha.
    out, _ = run(_tracks(builder, {"name": "Audience"}), rule="tracks_need_distinct_rules")
    assert out.tracks.items == []
    out, _ = run(_tracks({"name": "Hacker", "team_max": 4, "hours": 7}, {"name": "Volunteer"}),
                 rule="tracks_need_distinct_rules")  # fmt: skip
    assert out.tracks.items == []
    # Temas com as mesmas regras ("Track 1", "Track 2") não são trilhas.
    themes = [{"name": f"Track {i}", "team_min": 1, "team_max": 3, "hours": 24} for i in (1, 2)]
    out, ch = run(_tracks(*themes), rule="tracks_need_distinct_rules")
    assert out.tracks.items == [] and ch[0].field == "tracks.items"
    out, _ = run(_tracks(builder), rule="tracks_need_distinct_rules")
    assert out.tracks.items == []


def test_pp9_swaps_rules_of_pp8() -> None:
    r = postprocess.RULESETS["pp9"]
    assert "open_pt_false_needs_place" not in r and "open_pt_false_needs_place_v2" in r
    assert "hack_in_name" not in r and "hack_in_name_fills_null_v2" in r
    assert {"students_true_needs_cue", "tracks_need_distinct_rules"} <= set(r)
    assert "open_pt_true_finds_world_quote" in r
    assert set(postprocess.RULESETS["pp8"]) - set(r) == {
        "open_pt_false_needs_place", "hack_in_name", "hack_in_name_fills_null"
    }  # fmt: skip


def test_true_finds_world_quote_in_the_text() -> None:
    text = (
        "Open to everyone: school students, college students and professionals.\n"
        "A space-themed CTF open to hackers, students and professionals worldwide."
    )
    first = "Open to everyone: school students, college students and professionals"
    e = ex(eligibility={"open_to_portugal": True, "students_ok": True, "quote": first})
    rules = ("open_pt_true_finds_world_quote", "open_pt_true_needs_world")
    out, _ = postprocess.apply(e, None, text, rules)
    assert out.eligibility.open_to_portugal is True
    assert out.eligibility.quote.endswith("students and professionals worldwide")
    # Sem uma frase aberta ao mundo no texto, a prova falta e o true cai.
    out, _ = postprocess.apply(e, None, text.splitlines()[0], rules)
    assert out.eligibility.open_to_portugal is None
