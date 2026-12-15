"""Research studies A to I are added to the ledger once, after what was already there."""

from __future__ import annotations

import json

from nfl_pipeline.cli import main
from nfl_pipeline.predict.ledger import Ledger
from nfl_pipeline.predict.studies import STUDIES, add_studies
from nfl_pipeline.storage import LocalStorage


def gate_decision() -> dict:
    return {
        "promote": False,
        "reason": "within the noise margin",
        "champion_mae": 4.50,
        "challenger_mae": 4.49,
        "improvement": 0.01,
    }


def test_studies_go_after_the_existing_entries_and_leave_them_alone(tmp_path):
    ledger = Ledger.load(LocalStorage(tmp_path))
    ledger.record("2026-j-first", "h", "c", gate_decision())
    before = ledger.entries[0].model_dump()

    added = add_studies(ledger)

    assert len(added) == len(STUDIES) == 8
    assert ledger.entries[0].model_dump() == before
    assert [e.entry_id for e in ledger.entries[1:]] == added


def test_adding_studies_twice_changes_nothing(tmp_path):
    storage = LocalStorage(tmp_path)
    ledger = Ledger.load(storage)
    add_studies(ledger)
    ledger.save()

    again = Ledger.load(storage)
    assert add_studies(again) == []
    assert len(again.entries) == len(STUDIES)


def test_a_study_has_no_scores_and_keeps_the_date_it_was_run(tmp_path):
    ledger = Ledger.load(LocalStorage(tmp_path))
    add_studies(ledger)

    for entry in ledger.entries:
        assert entry.metric == "research"
        assert entry.champion_score is None
        assert entry.challenger_score is None
        assert entry.improvement is None
        assert entry.proposed_at == "2026-09-18"
    assert [e.entry_id.split("-")[1] for e in ledger.entries] == list("abdefghi")


def test_study_wording_follows_the_public_voice():
    text = json.dumps(STUDIES, ensure_ascii=False).lower()
    for banned in ("—", " we ", " our ", "honest", "genuinely", "actually", "simply"):
        assert banned not in text


def test_the_cli_records_the_studies_without_a_warehouse(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path))
    assert main(["experiment", "--add-studies"]) == 0
    assert "added 8 studies" in capsys.readouterr().out
    assert len(Ledger.load(LocalStorage(tmp_path / "predictions")).entries) == 8
