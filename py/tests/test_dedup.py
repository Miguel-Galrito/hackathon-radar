from radar import dedup
from radar.dedup import find_duplicates
from tests.conftest import make_item


def test_same_url_ignoring_scheme_www_and_slash() -> None:
    a = make_item("a", source="luma", url="https://luma.com/abc")
    b = make_item("b", source="hackathonmaxxing", url="http://www.luma.com/abc/")
    assert find_duplicates([a, b]) == {b.key: a.key}


def test_name_prefix_same_day() -> None:
    a = make_item("1", source="hackathonmaxxing", name="AI Hacking Lisbon",
                  starts_at="2026-12-10T18:00:00Z")  # fmt: skip
    b = make_item("2", source="hackathonmaxxing",
                  name="AI Hacking Lisbon: 2 Challenges. Win $15 Gift Cards!",
                  starts_at="2026-12-10T18:00:00Z")  # fmt: skip
    assert len(find_duplicates([a, b])) == 1


def test_same_name_other_day_is_not_duplicate() -> None:
    a = make_item("1", source="luma", name="AI Builders Lisbon", starts_at="2027-01-27T18:00:00Z")
    b = make_item("2", source="luma", name="AI Builders Lisbon", starts_at="2027-03-24T18:00:00Z")
    assert find_duplicates([a, b]) == {}


def test_short_prefix_is_not_enough() -> None:
    a = make_item("1", name="Hack", starts_at="2027-01-10T10:00:00Z")
    b = make_item("2", name="Hack Club Winter", starts_at="2027-01-10T10:00:00Z")
    assert find_duplicates([a, b]) == {}


def test_primary_source_wins() -> None:
    mlh = make_item("m", source="mlh", name="Techacks 5.0", starts_at="2027-01-15T13:00:00Z")
    dev = make_item("d", source="devfolio", name="Techacks 5.0", starts_at="2027-01-15T03:30:00Z")
    assert find_duplicates([mlh, dev]) == {mlh.key: dev.key}


def test_grouping_matches_the_pairwise_rule() -> None:
    """O agrupamento por URL e por dia (D81) dá o mesmo que comparar todos os pares."""
    names = ["Nova AI Night", "Nova AI Night Lisbon", "Hack", "Hack Day", "Outro Evento Grande"]
    items = [
        make_item(
            f"i{n}",
            name=names[n % 5],
            source=("luma", "unstop", "mlh")[n % 3],
            url=f"https://x.test/{n % 7}" if n % 4 == 0 else f"https://x.test/unico-{n}",
            starts_at=None if n % 6 == 0 else f"2026-12-{10 + n % 3:02d}T18:00:00Z",
        )
        for n in range(40)
    ]
    group = {it.key: {it.key} for it in items}
    for i, a in enumerate(items):
        for b in items[i + 1 :]:
            if dedup._same(a, b) and group[a.key] is not group[b.key]:
                merged = group[a.key] | group[b.key]
                for k in merged:
                    group[k] = merged
    dups = dedup.find_duplicates(items)
    for it in items:
        kept = dups.get(it.key, it.key)
        assert kept in group[it.key]
        assert {k for k in group if dups.get(k, k) == kept} == group[it.key]
