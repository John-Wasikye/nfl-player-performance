"""The weekly loop: evidence and verdict stay separate, and nothing ships itself."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from nfl_pipeline.predict import experiment
from nfl_pipeline.predict.candidates import Candidate, CandidateResult
from nfl_pipeline.predict.experiment import (
    ExperimentError,
    list_candidates,
    pending_candidates,
    run_candidate,
    run_pending,
)
from nfl_pipeline.predict.ledger import Ledger
from nfl_pipeline.predict.proposals import REGISTRY
from nfl_pipeline.storage import LocalStorage

NOW = datetime(2026, 12, 16, 16, 0, tzinfo=timezone.utc)


def test_every_registered_candidate_states_a_hypothesis():
    """A change with no stated reason cannot be shown to be wrong, so it is not an experiment."""
    for name, hypothesis in list_candidates():
        assert len(hypothesis) > 40, f"{name} has no real hypothesis"


def test_every_registered_candidate_declares_what_it_adds():
    for candidate in REGISTRY.values():
        assert candidate.adds, f"{candidate.name} declares no new columns"


def test_an_unknown_candidate_is_refused_by_name(tmp_path):
    with pytest.raises(ExperimentError, match="no candidate named"):
        run_candidate(
            tmp_path / "warehouse.duckdb",
            LocalStorage(tmp_path),
            "not_a_real_candidate",
            datetime.now(timezone.utc),
        )


def test_the_registry_is_keyed_by_the_candidates_own_name():
    """A mismatch would record one experiment under another's name in the ledger."""
    for key, candidate in REGISTRY.items():
        assert key == candidate.name


def _full_feature_frame(rows: int = 200, seed: int = 0):
    """Made-up data with every column the feature store provides, as `load_features` returns it."""
    import numpy as np
    import pandas as pd

    from nfl_pipeline.predict.features import CONTEXT_COLUMNS, FEATURE_COLUMNS, POSITIONS

    rng = np.random.default_rng(seed)
    data = {column: rng.gamma(3.0, 3.0, rows) for column in FEATURE_COLUMNS}
    data.update(
        {
            "player_id": [f"X{i:03d}" for i in range(rows)],
            "season": 2025,
            "week": 4,
            "position_group": [POSITIONS[i % len(POSITIONS)] for i in range(rows)],
            "team": "KC",
            "opponent_team": "BUF",
            "game_id": "2025_04_KC_BUF",
            "injury_status": None,
            "is_questionable": 0.0,
            "actual_ppr": rng.gamma(3.0, 3.0, rows),
        }
    )
    for column in ("ppr_mean3", "ppr_season_avg", "implied_team_total"):
        data[column][::7] = np.nan
    data["ppr_season_avg"][1::7] = 0.0
    frame = pd.DataFrame(data)
    frame["position_code"] = frame.position_group.map({p: i for i, p in enumerate(POSITIONS)})
    assert set(CONTEXT_COLUMNS) <= set(frame.columns)
    return frame


@pytest.mark.parametrize("name", sorted(REGISTRY))
def test_every_registered_candidate_is_legal_on_the_full_feature_frame(name):
    """A merged candidate is run by the gate on AWS without a person watching, so it must pass the
    same checks there before it can merge: every feature-store column present, gaps and zeros
    included, no rows lost, no outcome read, no infinities."""
    import numpy as np

    from nfl_pipeline.predict.candidates import _reject_forbidden_reads

    candidate = REGISTRY[name]
    frame = _full_feature_frame()

    _reject_forbidden_reads(candidate, frame)
    out = candidate.apply(frame)

    for column in candidate.adds:
        assert not np.isinf(out[column].astype(float)).any(), f"{name} produced an infinity"


@pytest.mark.parametrize("name", sorted(REGISTRY))
def test_every_registered_candidate_has_its_own_test(name):
    """The shared checks say a candidate is legal, not that it computes what its hypothesis says.
    Each one needs a test on made-up data that pins its values."""
    from pathlib import Path

    tests = Path(__file__).resolve().parent
    source = "\n".join(path.read_text(encoding="utf-8") for path in tests.glob("test_*.py"))
    assert f'REGISTRY["{name}"]' in source, f"no test uses REGISTRY[{name!r}]"


def test_a_candidate_dividing_by_a_zero_baseline_does_not_produce_infinity():
    """Plenty of players average zero, and an infinity is something a tree will happily split on."""
    import numpy as np
    import pandas as pd

    frame = pd.DataFrame(
        {
            "player_id": ["A", "B"],
            "season": [2025, 2025],
            "week": [4, 4],
            "ppr_mean3": [8.0, 8.0],
            "ppr_mean5": [8.0, 8.0],
            "ppr_mean10": [0.0, 4.0],
            "ppr_season_avg": [0.0, 4.0],
            "actual_ppr": [8.0, 8.0],
        }
    )

    out = REGISTRY["form_versus_baseline"].apply(frame)

    assert not np.isinf(out.form_versus_baseline).any()
    assert pd.isna(out.form_versus_baseline.iloc[0])
    assert out.form_versus_baseline.iloc[1] == pytest.approx(2.0)


def test_form_scaled_by_team_total_scales_recent_form_and_keeps_gaps_missing():
    import numpy as np
    import pandas as pd

    frame = pd.DataFrame(
        {
            "player_id": ["A", "B", "C", "D"],
            "season": [2025] * 4,
            "week": [4] * 4,
            "ppr_mean5": [10.0, None, 10.0, None],
            "ppr_mean10": [6.0, 8.0, 6.0, None],
            "implied_team_total": [33.0, 11.0, None, 22.0],
            "actual_ppr": [0.0, 50.0, 3.0, 9.0],
        }
    )

    out = REGISTRY["form_scaled_by_team_total"].apply(frame)
    column = out.form_scaled_by_team_total

    assert column.iloc[0] == pytest.approx(15.0)
    assert column.iloc[1] == pytest.approx(4.0)
    assert pd.isna(column.iloc[2])
    assert pd.isna(column.iloc[3])
    assert not np.isinf(column.astype(float)).any()
    blinded = frame.assign(actual_ppr=np.nan)
    pd.testing.assert_series_equal(
        REGISTRY["form_scaled_by_team_total"].apply(blinded).form_scaled_by_team_total, column
    )


def test_a_candidate_cannot_be_recorded_twice_on_the_same_day(tmp_path, monkeypatch):
    """The entry id is the date plus the name, and the ledger refuses a repeat."""
    from nfl_pipeline.predict.ledger import Ledger

    ledger = Ledger.load(LocalStorage(tmp_path))
    ledger.record(
        "2026-09-19-form_versus_baseline",
        "h",
        "c",
        {
            "promote": False,
            "reason": "already tested",
            "champion_mae": 4.5,
            "challenger_mae": 4.5,
            "improvement": 0.0,
        },
    )
    ledger.save()

    reloaded = Ledger.load(LocalStorage(tmp_path))
    with pytest.raises(ValueError, match="already in the ledger"):
        reloaded.record(
            "2026-09-19-form_versus_baseline",
            "h",
            "c",
            {
                "promote": True,
                "reason": "second try got lucky",
                "champion_mae": 4.5,
                "challenger_mae": 4.2,
                "improvement": 0.3,
            },
        )


def _verdict(promote: bool) -> dict:
    return {
        "promote": promote,
        "reason": "cleared the gate" if promote else "not enough",
        "champion_mae": 4.5,
        "challenger_mae": 4.4 if promote else 4.5,
        "improvement": 0.1 if promote else 0.0,
    }


def _candidate(name: str) -> Candidate:
    return Candidate(name=name, hypothesis=f"{name} helps", adds=(name,), build=lambda f: f)


def test_a_candidate_with_a_verdict_on_any_date_is_not_pending(tmp_path, monkeypatch):
    monkeypatch.setattr(
        experiment, "REGISTRY", {n: _candidate(n) for n in ("old_idea", "new_idea", "newer")}
    )
    ledger = Ledger.load(LocalStorage(tmp_path))
    ledger.record("2026-09-19-old_idea", "h", "c", _verdict(False))

    assert pending_candidates(ledger) == ["new_idea", "newer"]


def test_research_studies_do_not_count_as_a_candidate_being_tried(tmp_path, monkeypatch):
    """Study ids are `2026-a-...`, not a date, so a study can never mark a candidate as done."""
    monkeypatch.setattr(experiment, "REGISTRY", {"home_field": _candidate("home_field")})
    ledger = Ledger.load(LocalStorage(tmp_path))
    ledger.record("2026-a-home_field", "h", "c", _verdict(True))

    assert pending_candidates(ledger) == ["home_field"]


def test_run_pending_records_each_waiting_candidate_and_reports_failures(tmp_path, monkeypatch):
    registry = {n: _candidate(n) for n in ("judged", "broken", "fresh")}
    monkeypatch.setattr(experiment, "REGISTRY", registry)
    monkeypatch.setattr(experiment, "_features", lambda _warehouse: None)

    def fake_evaluate(candidate, _features):
        if candidate.name == "broken":
            raise ValueError("it read the outcome")
        return CandidateResult(
            name=candidate.name,
            hypothesis=candidate.hypothesis,
            adds=candidate.adds,
            decision=_verdict(True),
            champion={"mae": 4.5},
            challenger={"mae": 4.4, "interval_coverage": 0.8},
        )

    monkeypatch.setattr(experiment, "evaluate", fake_evaluate)
    records = LocalStorage(tmp_path)
    ledger = Ledger.load(records)
    ledger.record("2026-12-01-judged", "h", "c", _verdict(False))
    ledger.save()

    outcome = run_pending(tmp_path / "warehouse.duckdb", records, NOW)

    assert [r.name for r in outcome.ran] == ["fresh"]
    assert set(outcome.failed) == {"broken"}
    ids = [e.entry_id for e in Ledger.load(records).entries]
    assert ids == ["2026-12-01-judged", f"{NOW:%Y-%m-%d}-fresh"]
