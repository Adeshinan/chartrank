"""Golden pairs (task 1.4): the 30 reference cases and the ★ agreement.

All tests are blocking, including the agreement between the ★ and the human
choices: at least 70 % since task 2.4 (run ``pytest tests/golden -s`` to see
the report).
"""

import string

import golden
import pytest

import chartrank as cr


@pytest.fixture(scope="module")
def pairs() -> list[dict[str, object]]:
    return golden.load_pairs()


def test_there_are_30_pairs_with_unique_ids(pairs: list[dict[str, object]]) -> None:
    ids = [pair["id"] for pair in pairs]
    assert len(ids) == 30
    assert len(set(ids)) == 30


def test_every_intent_is_covered(pairs: list[dict[str, object]]) -> None:
    assert {pair["intent"] for pair in pairs} == {
        "compare",
        "distribution",
        "relationship",
        "composition",
        "trend",
    }


@pytest.mark.parametrize("pair", golden.load_pairs(), ids=lambda pair: pair["id"])
def test_every_pair_offers_a_real_choice(pair: dict[str, object]) -> None:
    key = golden.shuffled_kinds(pair)
    assert 2 <= len(key) <= 5
    assert list(key) == list(string.ascii_uppercase[: len(key)])
    assert golden.star_kind(pair) in key.values()


@pytest.mark.parametrize("pair", golden.load_pairs(), ids=lambda pair: pair["id"])
def test_shown_order_is_frozen_and_matches_the_catalog(pair: dict[str, object]) -> None:
    # The letters testers answered with must keep pointing to the same charts,
    # whatever the catalog order becomes; and the same charts must still exist.
    assert pair.get("shown"), "freeze the order shown to testers in pairs.yaml"
    data = golden.load_data(str(pair["data"]))
    current = {
        c.spec.kind for c in cr.suggest(data, pair["x"], pair["y"], pair["intent"])
    }
    assert set(pair["shown"]) == current  # type: ignore[arg-type]


def test_shuffle_is_the_same_every_time(pairs: list[dict[str, object]]) -> None:
    pair = pairs[0]
    assert golden.shuffled_kinds(pair) == golden.shuffled_kinds(pair)


def test_shuffle_does_not_always_put_the_star_first(
    pairs: list[dict[str, object]],
) -> None:
    star_in_a = sum(golden.shuffled_kinds(p)["A"] == golden.star_kind(p) for p in pairs)
    assert star_in_a < len(pairs) / 2


def test_majority_and_ties() -> None:
    assert golden.majority(["B", "A", "B"]) == ["B"]
    assert golden.majority(["A", "B"]) == ["A", "B"]
    assert golden.majority([]) == []


def test_hesitation_between_two_charts_is_a_tie(
    tmp_path: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    sheet = tmp_path / "answers.csv"  # type: ignore[operator]
    sheet.write_text("pair,tester_1\np1, a / C \n", encoding="utf-8")
    monkeypatch.setattr(golden, "ANSWERS_FILE", sheet)
    letters = golden.load_answers()["p1"]
    assert letters == ["A", "C"]
    assert golden.majority(letters) == ["A", "C"]


def test_report_without_answers() -> None:
    assert "no answer yet" in golden.report([])


def test_report_counts_agreement_and_lists_disagreements() -> None:
    rows = [
        golden.PairResult("p1", "box", ("box",), 3, 4),
        golden.PairResult("p2", "box", ("violin",), 3, 4),
    ]
    text = golden.report(rows)
    assert "★ agreement: 1/2 (50%)" in text
    assert "chance level 25%" in text
    assert "p2: ★ box, humans violin" in text


#: Minimum share of pairs where the ★ is the chart most testers chose.
MIN_AGREEMENT = 0.70


def test_agreement_is_at_least_70_percent() -> None:
    """Blocking since task 2.4 (pytest -s prints the full report)."""
    rows = golden.results()
    print("\n" + golden.report(rows))
    assert rows, "no answer in tests/golden/answers.csv"
    agreement = sum(row.agrees for row in rows) / len(rows)
    assert agreement >= MIN_AGREEMENT, golden.report(rows)
