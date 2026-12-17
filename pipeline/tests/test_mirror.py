import json

import pytest

from nfl_pipeline.cli import main
from nfl_pipeline.mirror import MirrorConflict, mirror_records
from nfl_pipeline.storage import LocalStorage


def ledger(*ids: str) -> bytes:
    entries = [{"entry_id": entry_id, "promoted": False} for entry_id in ids]
    return json.dumps({"entries": entries}, indent=2).encode("utf-8")


@pytest.fixture
def s3(tmp_path):
    return LocalStorage(tmp_path / "s3")


@pytest.fixture
def git(tmp_path):
    return LocalStorage(tmp_path / "git")


def test_copies_new_locked_weeks_frozen_files_and_the_ledger(s3, git):
    s3.put_bytes("2026/week_05.json", b"lock 5")
    s3.put_bytes("2026/frozen/week_08.json", b"frozen 8")
    s3.put_bytes("ledger.json", ledger("a", "b"))

    result = mirror_records(s3, git)

    assert result.added == ["2026/frozen/week_08.json", "2026/week_05.json"]
    assert result.ledger_entries_added == ["a", "b"]
    assert result.changed
    assert git.get_bytes("2026/week_05.json") == b"lock 5"
    assert git.get_bytes("2026/frozen/week_08.json") == b"frozen 8"
    assert git.get_bytes("ledger.json") == ledger("a", "b")


def test_nothing_changes_when_git_is_already_up_to_date(s3, git):
    for storage in (s3, git):
        storage.put_bytes("2026/week_05.json", b"lock 5")
        storage.put_bytes("ledger.json", ledger("a"))

    result = mirror_records(s3, git)

    assert not result.changed
    assert result.unchanged == 1
    assert result.added == [] and result.ledger_entries_added == []


def test_appends_new_ledger_entries_and_writes_the_s3_bytes(s3, git):
    git.put_bytes("ledger.json", ledger("a"))
    s3.put_bytes("ledger.json", ledger("a", "b"))

    result = mirror_records(s3, git)

    assert result.ledger_entries_added == ["b"]
    assert git.get_bytes("ledger.json") == ledger("a", "b")


def test_a_locked_week_that_differs_fails_and_writes_nothing(s3, git):
    s3.put_bytes("2026/week_05.json", b"original")
    git.put_bytes("2026/week_05.json", b"edited")
    s3.put_bytes("2026/week_06.json", b"lock 6")
    s3.put_bytes("ledger.json", ledger("a", "b"))
    git.put_bytes("ledger.json", ledger("a"))

    with pytest.raises(MirrorConflict, match="2026/week_05.json"):
        mirror_records(s3, git)

    assert git.get_bytes("2026/week_06.json") is None
    assert git.get_bytes("ledger.json") == ledger("a")


def test_a_rewritten_ledger_entry_fails(s3, git):
    git.put_bytes("ledger.json", ledger("a", "b"))
    s3.put_bytes("ledger.json", ledger("a", "c", "d"))

    with pytest.raises(MirrorConflict, match="entry 2 differs"):
        mirror_records(s3, git)

    assert git.get_bytes("ledger.json") == ledger("a", "b")


def test_a_shorter_ledger_in_s3_fails(s3, git):
    git.put_bytes("ledger.json", ledger("a", "b"))
    s3.put_bytes("ledger.json", ledger("a"))

    with pytest.raises(MirrorConflict, match="only grows"):
        mirror_records(s3, git)


def test_other_keys_are_reported_and_left_alone(s3, git):
    s3.put_bytes("notes/readme.txt", b"x")
    s3.put_bytes("2026/week_5.json", b"x")
    git.put_bytes("2025/week_18.json", b"only here")

    result = mirror_records(s3, git)

    assert result.ignored == ["2026/week_5.json", "notes/readme.txt"]
    assert result.only_in_git == ["2025/week_18.json"]
    assert git.get_bytes("notes/readme.txt") is None
    assert not result.changed


def test_cli_mirrors_from_the_records_storage(tmp_path, monkeypatch, capsys):
    records = LocalStorage(tmp_path / "data" / "predictions")
    records.put_bytes("2026/week_05.json", b"lock 5")
    records.put_bytes("ledger.json", ledger("a"))
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path / "data"))

    code = main(["mirror-records", "--to", str(tmp_path / "repo")])

    assert code == 0
    assert (tmp_path / "repo" / "2026" / "week_05.json").read_bytes() == b"lock 5"
    out = capsys.readouterr().out
    assert "added 2026/week_05.json" in out
    assert "ledger: 1 new entry (a)" in out


def test_cli_exits_1_on_a_conflict(tmp_path, monkeypatch, capsys):
    LocalStorage(tmp_path / "data" / "predictions").put_bytes("2026/week_05.json", b"one")
    LocalStorage(tmp_path / "repo").put_bytes("2026/week_05.json", b"two")
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path / "data"))

    code = main(["mirror-records", "--to", str(tmp_path / "repo")])

    assert code == 1
    assert "mirror refused" in capsys.readouterr().err
