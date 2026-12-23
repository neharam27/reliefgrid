import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from ai.eval import metrics, report, run_eval
from ai.eval.generate import DATASET, build
from ai.eval.metrics import Row
from ai.eval.run_eval import GATED, check, load
from ai.schemas import NEED_TYPES, VULNERABLE, WATER_LEVELS
from app.config import Settings


def test_the_committed_dataset_is_what_the_generator_makes() -> None:
    # Edit generate.py or seeds.py, then run `python -m ai.eval.generate` and commit the result.
    committed = [json.loads(line) for line in DATASET.read_text(encoding="utf-8").splitlines()]
    assert committed == json.loads(json.dumps(build()))


def test_the_dataset_is_big_and_varied_enough() -> None:
    rows = load(None)
    assert len(rows) >= 300
    assert len({r["group"] for r in rows if r["group"]}) >= 40
    kinds = Counter("spam" if r["labels"]["is_spam"] else r["lang"] for r in rows)
    assert kinds["en"] > 60 and kinds["tanglish"] > 60 and kinds["ta"] > 50
    assert 0.07 <= kinds["spam"] / len(rows) <= 0.15
    assert len({r["id"] for r in rows}) == len(rows)


def test_every_label_is_valid() -> None:
    for row in load(None):
        labels = row["labels"]
        assert set(labels["need_types"]) <= set(NEED_TYPES), row["id"]
        assert set(labels["vulnerable"]) <= set(VULNERABLE), row["id"]
        assert labels["water_level"] in (None, *WATER_LEVELS), row["id"]
        assert labels["urgency"] in metrics.LEVELS, row["id"]
        if labels["is_spam"]:
            assert not labels["need_types"], row["id"]


def test_a_group_is_one_incident_told_several_times() -> None:
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in load(None):
        if row["group"]:
            groups.setdefault(row["group"], []).append(row["labels"])
    assert groups
    for members in groups.values():
        assert len(members) >= 2
        assert all(m == members[0] for m in members)
    # Different groups never describe the same place, needs and people.
    keys = [
        (m[0]["place"], tuple(m[0]["need_types"]), tuple(m[0]["vulnerable"]))
        for m in groups.values()
    ]
    assert len(keys) == len(set(keys))


def test_a_limited_run_is_always_the_same_slice() -> None:
    assert [r["id"] for r in load(50)] == [r["id"] for r in load(50)]
    assert len(load(50)) == 50


def row(**changes: object) -> Row:
    base: dict[str, object] = {
        "id": "x",
        "lang": "en",
        "group": None,
        "gold": {
            "need_types": ["food"],
            "vulnerable": [],
            "people_count": 2,
            "water_level": None,
            "is_spam": False,
            "urgency": "medium",
            "place": "Adyar",
        },
        "gold_point": (13.0, 80.25),
        "need_types": ["food"],
        "vulnerable": [],
        "people_count": 2,
        "water_level": None,
        "is_spam": False,
        "urgency": "medium",
        "confidence": 0.9,
        "point": (13.0, 80.25),
        "embedding": [1.0, 0.0],
        "seconds": 0.01,
    }
    return Row(**(base | changes))  # type: ignore[arg-type]


def test_set_scores_count_each_label() -> None:
    score = metrics.set_prf([({"food", "water"}, {"food", "rescue"})])
    assert (round(score.precision, 2), round(score.recall, 2)) == (0.5, 0.5)
    assert (
        metrics.set_prf([(set(), set())]).f1 == 0.0
        or metrics.set_prf([(set(), set())]).recall == 1.0
    )


def test_a_place_is_right_when_within_a_kilometre_and_a_half() -> None:
    assert metrics.located_correctly(row())
    assert metrics.located_correctly(row(point=(13.01, 80.25)))
    assert not metrics.located_correctly(row(point=(13.1, 80.25)))
    assert not metrics.located_correctly(row(point=None))
    assert metrics.located_correctly(row(gold_point=None, point=None))
    assert not metrics.located_correctly(row(gold_point=None))


def test_duplicates_need_the_same_group_to_count_as_found() -> None:
    a = row(id="a", group="g1")
    b = row(id="b", group="g1")
    c = row(id="c", group=None)
    far = row(id="d", group="g1", point=(13.1, 80.25))
    [found] = metrics.duplicate_scores([a, b, c], [0.85])
    # c looks identical to a and b and is next door: a wrongly merged pair lowers precision.
    assert found.gold_pairs == 1
    assert found.prf.recall == 1.0
    assert found.prf.precision == pytest.approx(1 / 3)
    [split] = metrics.duplicate_scores([a, far], [0.85])
    assert split.prf.recall == 0.0  # too far apart to be merged


def test_seeds_are_not_scored_for_duplicates() -> None:
    [found] = metrics.duplicate_scores([row(id="seed-001"), row(id="seed-002")], [0.85])
    assert found.prf.support == 0


def test_summary_counts_under_triage() -> None:
    rows = [
        row(id="a", urgency="low"),
        row(id="b"),
        row(
            id="c",
            urgency="critical",
            gold={**row().gold, "urgency": "critical"},
        ),
    ]
    summary = metrics.summarise(rows, [0.85])
    assert summary["urgency_under_triage_rate"] == pytest.approx(1 / 3, abs=1e-3)
    assert summary["critical_recall"] == 1.0
    assert summary["urgency_confusion"][1][0] == 1


def test_the_check_fails_below_the_baseline_and_passes_within_tolerance() -> None:
    baseline = json.loads(json.dumps(_scores(0.9)))
    assert check(_scores(0.9), baseline) == []
    assert check(_scores(0.89), baseline) == []
    problems = check(_scores(0.8), baseline)
    assert len(problems) == len(GATED)
    assert "below the baseline" in problems[0]


def _scores(value: float) -> dict[str, object]:
    result: dict[str, object] = {}
    for path in GATED:
        node = result
        for key in path[:-1]:
            node = node.setdefault(key, {})  # type: ignore[assignment]
        node[path[-1]] = value
    return result


def test_cost_is_free_without_a_model_and_unknown_without_prices() -> None:
    assert run_eval.cost_per_thousand("fake", ["help"], None, None) == 0.0
    assert run_eval.cost_per_thousand("anthropic", ["help"], None, 5.0) is None


def test_cost_grows_with_the_price() -> None:
    cheap = run_eval.cost_per_thousand("anthropic", ["help"], 1.0, 5.0)
    dear = run_eval.cost_per_thousand("anthropic", ["help"], 2.0, 10.0)
    assert cheap is not None and dear is not None
    assert dear == pytest.approx(2 * cheap, abs=0.001)


def _run(monkeypatch: pytest.MonkeyPatch, *args: str) -> int:
    monkeypatch.setattr("sys.argv", ["run_eval", *args])
    return run_eval.main()


def test_the_runner_scores_a_slice_and_writes_the_result(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "result.json"
    assert _run(monkeypatch, "--limit", "20", "--out", str(out)) == 0
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["run"]["dataset_messages"] == 20
    assert result["run"]["provider"] == "fake"
    assert result["cost_per_1000_usd"] == 0.0
    assert "20 messages" in capsys.readouterr().out


def test_the_runner_refuses_to_spend_money_without_being_told_to(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "result.json"
    assert _run(monkeypatch, "--provider", "anthropic", "--limit", "5", "--out", str(out)) == 2
    assert not out.exists()
    assert "--confirm-paid" in capsys.readouterr().err


def test_the_runner_fails_below_the_baseline_and_passes_at_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "result.json"
    assert _run(monkeypatch, "--limit", "20", "--out", str(out)) == 0
    result = json.loads(out.read_text(encoding="utf-8"))

    baseline = tmp_path / "baseline.json"
    monkeypatch.setattr(run_eval, "BASELINE", baseline)
    baseline.write_text(json.dumps(result), encoding="utf-8")
    assert _run(monkeypatch, "--limit", "20", "--out", str(out), "--check") == 0

    # A baseline that the run cannot reach is a regression.
    for path in GATED:
        node = result
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = 1.5
    baseline.write_text(json.dumps(result), encoding="utf-8")
    assert _run(monkeypatch, "--limit", "20", "--out", str(out), "--check") == 1
    assert "REGRESSION" in capsys.readouterr().err


def test_a_paid_provider_is_priced_per_thousand_messages_only_when_prices_are_given() -> None:
    texts = ["Water at chest level in Velachery, two elderly people upstairs"] * 3
    assert run_eval.cost_per_thousand("anthropic", texts, None, None) is None
    cost = run_eval.cost_per_thousand("anthropic", texts, 3.0, 15.0)
    assert cost is not None and cost > 0
    assert run_eval.cost_per_thousand("anthropic", texts, 6.0, 30.0) == pytest.approx(
        cost * 2, rel=0.01
    )


def test_the_report_turns_results_into_a_document_and_four_charts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    results = tmp_path / "results"
    results.mkdir()
    committed = report.RESULTS
    for path in committed.glob("*.json"):
        (results / path.name).write_bytes(path.read_bytes())
    monkeypatch.setattr(report, "RESULTS", results)
    monkeypatch.setattr(report, "MEDIA", tmp_path / "media")
    monkeypatch.setattr(report, "DOC", tmp_path / "ai-eval.md")

    report.main()

    assert sorted(p.name for p in (tmp_path / "media").glob("*.png")) == [
        "ai-eval-calibration.png",
        "ai-eval-dedup.png",
        "ai-eval-fields.png",
        "ai-eval-urgency.png",
    ]
    document = (tmp_path / "ai-eval.md").read_text(encoding="utf-8")
    assert "Needs found" in document
    # The committed results include a language model's full run, shown beside the keyword rules.
    assert "llama3.1:8b + fake embeddings" in document
    assert "keyword rules + fake embeddings" in document


def test_the_report_says_so_when_there_are_no_results(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(report, "RESULTS", tmp_path)
    monkeypatch.setattr(report, "MEDIA", tmp_path / "media")
    with pytest.raises(SystemExit, match="No results yet"):
        report.main()


@pytest.mark.parametrize(
    ("settings", "free"),
    [
        ({"llm_provider": "fake"}, True),
        ({"llm_provider": "anthropic"}, False),
        ({"llm_provider": "openai"}, False),
        ({"llm_provider": "openai", "openai_base_url": "http://127.0.0.1:11434/v1"}, True),
        ({"llm_provider": "openai", "openai_base_url": "http://localhost:8000/v1"}, True),
        ({"llm_provider": "openai", "openai_base_url": "https://llm.example.com/v1"}, False),
        # Only the OpenAI-style provider can be pointed elsewhere.
        ({"llm_provider": "anthropic", "openai_base_url": "http://127.0.0.1:11434/v1"}, False),
    ],
)
def test_only_the_keyword_reader_and_a_model_on_this_machine_are_free(
    settings: dict[str, Any], free: bool
) -> None:
    assert run_eval.runs_here(Settings(**settings)) is free


async def test_a_run_carries_on_from_its_checkpoint_and_scores_the_same(tmp_path: Path) -> None:
    rows = load(12)
    settings = Settings(llm_provider="fake")
    checkpoint = tmp_path / "rows.jsonl"

    whole = await run_eval.run(settings, rows)
    # An interrupted run: only the first five messages were finished and saved.
    await run_eval.run(settings, rows[:5], checkpoint=checkpoint)
    assert len(checkpoint.read_text(encoding="utf-8").splitlines()) == 5

    resumed = await run_eval.run(settings, rows, checkpoint=checkpoint)

    assert len(checkpoint.read_text(encoding="utf-8").splitlines()) == 12  # five were not redone
    assert [r.id for r in resumed] == [r.id for r in whole]
    assert (
        metrics.summarise(resumed, run_eval.THRESHOLDS)["need_types"]
        == (metrics.summarise(whole, run_eval.THRESHOLDS)["need_types"])
    )
    # A finished checkpoint is read, not recomputed.
    again = await run_eval.run(settings, rows, checkpoint=checkpoint)
    assert len(checkpoint.read_text(encoding="utf-8").splitlines()) == 12
    assert [r.point for r in again] == [r.point for r in whole]
