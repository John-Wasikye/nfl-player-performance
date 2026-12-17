from __future__ import annotations

import logging

import httpx
import pytest
from conftest import FakeGitHub, make_parquet

from nfl_pipeline import cli
from nfl_pipeline.publish import PublishSummary

BASE = "https://github.com/nflverse/nflverse-data/releases/download"


@pytest.fixture
def fake_host(monkeypatch, tmp_path):
    """Point the CLI at a fake nflverse host and a temporary local data directory."""
    github = FakeGitHub()
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path / "data"))
    real_client = httpx.Client  # keep a reference: cli.httpx is the same module object
    monkeypatch.setattr(
        cli.httpx,
        "Client",
        lambda **_kwargs: real_client(transport=httpx.MockTransport(github.handler)),
    )
    return github


def test_successful_ingest_returns_zero_and_prints_a_summary(fake_host, capsys, tmp_path):
    fake_host.serve_timestamp("players", "t1")
    fake_host.serve(f"{BASE}/players/players.parquet", body=make_parquet())

    code = cli.main(["ingest", "--datasets", "players"])

    assert code == 0
    assert "1 ingested" in capsys.readouterr().out
    assert list((tmp_path / "data" / "raw" / "players").rglob("players.parquet"))


def test_request_urls_are_not_logged(fake_host):
    fake_host.serve_timestamp("players", "t1")
    fake_host.serve(f"{BASE}/players/players.parquet", body=make_parquet())

    cli.main(["ingest", "--datasets", "players"])

    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING


def test_failed_file_returns_nonzero_and_names_the_file(fake_host, capsys, monkeypatch):
    monkeypatch.setenv("MAX_ATTEMPTS", "1")
    fake_host.serve(f"{BASE}/players/players.parquet", status=500)

    code = cli.main(["ingest", "--datasets", "players"])

    assert code == 1
    assert "FAILED players/players.parquet" in capsys.readouterr().err


def test_unknown_dataset_is_a_usage_error(fake_host, capsys):
    code = cli.main(["ingest", "--datasets", "nope"])

    assert code == 2
    assert "unknown dataset" in capsys.readouterr().err


def test_bad_season_spec_is_a_usage_error(fake_host, capsys):
    code = cli.main(["ingest", "--seasons", "2025-2021"])

    assert code == 2
    assert "invalid season range" in capsys.readouterr().err


def test_seasons_option_selects_the_files(fake_host):
    for season in (2024, 2025):
        fake_host.serve(f"{BASE}/pbp/play_by_play_{season}.parquet", body=make_parquet())

    cli.main(["ingest", "--datasets", "pbp", "--seasons", "2024-2025"])

    assert f"{BASE}/pbp/play_by_play_2024.parquet" in fake_host.requests
    assert f"{BASE}/pbp/play_by_play_2025.parquet" in fake_host.requests


# --- publish and run ----------------------------------------------------------------------------


@pytest.fixture
def steps(monkeypatch):
    """Replace dbt and publish with recorders so `run` can be tested without either."""
    calls: list[str] = []
    outcome = {"dbt": 0, "publish_error": None}

    def fake_dbt(_settings):
        calls.append("dbt")
        return outcome["dbt"]

    def fake_publish(_warehouse, _storage, *, lake, now):
        calls.append("publish")
        if outcome["publish_error"]:
            raise cli.PublishError(outcome["publish_error"])
        return PublishSummary(season=2026, latest_week=2, files_written=7)

    monkeypatch.setattr(cli, "_run_dbt_build", fake_dbt)
    monkeypatch.setattr(cli, "publish", fake_publish)
    return calls, outcome


def test_publish_writes_to_the_site_store_and_reads_the_raw_store(
    fake_host, steps, monkeypatch, tmp_path
):
    seen = {}

    def capture(_warehouse, storage, *, lake, now):
        seen["site"], seen["lake"] = storage._root, lake._root
        return PublishSummary(season=2026, latest_week=2, files_written=1)

    monkeypatch.setattr(cli, "publish", capture)

    assert cli.main(["publish"]) == 0
    assert seen["site"] == tmp_path / "data" / "site"
    assert seen["lake"] == tmp_path / "data"


def serve_players(fake_host):
    fake_host.serve_timestamp("players", "t1")
    fake_host.serve(f"{BASE}/players/players.parquet", body=make_parquet())


def test_run_ingests_then_builds_then_publishes_in_order(fake_host, steps, capsys):
    calls, _ = steps
    serve_players(fake_host)

    code = cli.main(["run", "--datasets", "players"])

    assert code == 0
    assert calls == ["dbt", "publish"]
    assert "published season 2026 through week 2 (7 files)" in capsys.readouterr().out


def test_run_stops_before_dbt_when_the_ingest_fails(fake_host, steps, capsys, monkeypatch):
    calls, _ = steps
    monkeypatch.setenv("MAX_ATTEMPTS", "1")
    fake_host.serve(f"{BASE}/players/players.parquet", status=500)

    code = cli.main(["run", "--datasets", "players"])

    assert code == 1
    assert calls == []  # neither dbt nor publish ran
    assert "the ingest failed" in capsys.readouterr().err


def test_run_does_not_publish_when_dbt_tests_fail(fake_host, steps, capsys):
    calls, outcome = steps
    outcome["dbt"] = 1
    serve_players(fake_host)

    code = cli.main(["run", "--datasets", "players"])

    assert code == 1
    assert calls == ["dbt"]  # publish never ran
    assert "nothing was published" in capsys.readouterr().err


def test_run_reports_a_failed_publish(fake_host, steps, capsys):
    _, outcome = steps
    outcome["publish_error"] = "validation failed"
    serve_players(fake_host)

    code = cli.main(["run", "--datasets", "players"])

    assert code == 1
    assert "publish failed: validation failed" in capsys.readouterr().err


@pytest.fixture
def aws_run(fake_host, steps, monkeypatch, tmp_path):
    """`run` against S3-shaped storage, with dbt faked but still leaving a warehouse file behind."""
    from test_storage import FakeS3Client

    from nfl_pipeline.storage import S3Storage

    calls, _ = steps
    warehouse = tmp_path / "warehouse.duckdb"
    client = FakeS3Client()
    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    monkeypatch.setenv("WAREHOUSE_PATH", str(warehouse))
    monkeypatch.setattr(cli, "build_storage", lambda _settings: S3Storage("raw", client=client))
    monkeypatch.setattr(cli, "_run_ingest", lambda *_args: calls.append("ingest") or 0)

    def fake_dbt(_settings):
        calls.append("dbt")
        warehouse.write_bytes(b"duckdb bytes")
        return 0

    monkeypatch.setattr(cli, "_run_dbt_build", fake_dbt)
    return calls, client


def test_run_on_aws_uploads_the_snapshot_between_the_build_and_the_publish(aws_run):
    calls, client = aws_run

    code = cli.main(["run"])

    assert code == 0
    assert calls == ["ingest", "dbt", "publish"]
    assert client.objects[("raw", "warehouse/warehouse.duckdb")] == b"duckdb bytes"


def test_a_failed_snapshot_upload_still_publishes_but_does_not_exit_zero(
    aws_run, monkeypatch, capsys, caplog
):
    calls, _ = aws_run

    def broken(*_args):
        raise cli.SnapshotError("could not upload the warehouse snapshot: denied")

    monkeypatch.setattr(cli, "publish_snapshot", broken)

    code = cli.main(["run"])

    assert code == 1
    assert calls[-1] == "publish"
    assert "snapshot upload failed" in capsys.readouterr().err


def test_dbt_reads_the_bucket_directly_on_aws():
    from nfl_pipeline.config import Settings, dbt_raw_root, dbt_target

    local = Settings()
    aws = Settings(storage_backend="s3", s3_bucket="jw-nfl-raw")
    minio = Settings(storage_backend="s3", s3_endpoint_url="http://minio:9000")

    assert dbt_raw_root(aws) == "s3://jw-nfl-raw/raw"
    assert dbt_raw_root(local).endswith("raw")
    assert (dbt_target(local), dbt_target(aws), dbt_target(minio)) == ("dev", "aws", "minio")


def test_publish_command_reports_a_missing_warehouse(fake_host, capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("WAREHOUSE_PATH", str(tmp_path / "missing.duckdb"))

    code = cli.main(["publish"])

    assert code == 1
    assert "warehouse not found" in capsys.readouterr().err


# --- backtest -----------------------------------------------------------------------------------


def test_backtest_writes_the_summary_and_a_report(tmp_path, monkeypatch, capsys):
    from test_backtest import build_warehouse

    warehouse = build_warehouse(tmp_path / "w.duckdb")
    monkeypatch.setenv("WAREHOUSE_PATH", str(warehouse))
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path / "data"))
    report = tmp_path / "docs" / "backtest.md"

    code = cli.main(["backtest", "--report", str(report)])

    assert code == 0
    assert "# Backtest" in report.read_text(encoding="utf-8")
    assert (tmp_path / "data" / "backtest" / "summary.json").exists()
    assert "backtest done" in capsys.readouterr().out


def test_backtest_reports_a_warehouse_that_was_never_built(tmp_path, monkeypatch, capsys):
    import duckdb

    duckdb.connect(str(tmp_path / "w.duckdb")).close()
    monkeypatch.setenv("WAREHOUSE_PATH", str(tmp_path / "w.duckdb"))
    monkeypatch.setenv("LOCAL_DATA_DIR", str(tmp_path / "data"))

    code = cli.main(["backtest", "--report", str(tmp_path / "r.md")])

    assert code == 1
    assert "backtest failed" in capsys.readouterr().err


def test_run_pending_republishes_the_ledger_and_fails_loudly_on_a_broken_candidate(
    fake_host, monkeypatch, capsys, tmp_path
):
    import json

    from nfl_pipeline.predict.experiment import PendingResult, RunResult
    from nfl_pipeline.predict.ledger import Ledger
    from nfl_pipeline.storage import LocalStorage

    records = LocalStorage(tmp_path / "data" / "predictions")

    def fake_run_pending(_warehouse, store, now, _key):
        ledger = Ledger.load(store)
        ledger.record(
            "2026-12-16-fresh",
            "h",
            "c",
            {
                "promote": False,
                "reason": "not enough",
                "champion_mae": 4.5,
                "challenger_mae": 4.5,
                "improvement": 0.0,
            },
        )
        ledger.save()
        ran = RunResult("fresh", "2026-12-16-fresh", False, "not enough", 4.5, 4.5, 0.8)
        return PendingResult(ran=[ran], failed={"broken": "it read the outcome"})

    monkeypatch.setattr(cli, "run_pending", fake_run_pending)
    monkeypatch.setattr(cli, "pending_candidates", lambda _ledger: ["fresh", "broken"])
    monkeypatch.setattr(cli, "_have_warehouse", lambda _settings: True)

    code = cli.main(["experiment", "--run-pending"])

    out = capsys.readouterr()
    assert code == 1
    assert "fresh: REJECTED" in out.out
    assert "broken" in out.err
    published = json.loads(
        (tmp_path / "data" / "site" / "data" / "v1" / "ledger.json").read_text(encoding="utf-8")
    )
    assert [e["entry_id"] for e in published["entries"]] == ["2026-12-16-fresh"]
    assert Ledger.load(records).entries[0].entry_id == "2026-12-16-fresh"


def test_run_pending_with_nothing_waiting_succeeds_and_writes_nothing(
    fake_host, monkeypatch, capsys, tmp_path
):
    def no_warehouse_needed(_settings):
        raise AssertionError("fetched the warehouse with nothing to run")

    monkeypatch.setattr(cli, "pending_candidates", lambda _ledger: [])
    monkeypatch.setattr(cli, "_have_warehouse", no_warehouse_needed)

    assert cli.main(["experiment", "--run-pending"]) == 0
    assert "no candidates are waiting" in capsys.readouterr().out
    assert not (tmp_path / "data" / "site").exists()
