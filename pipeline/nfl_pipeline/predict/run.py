"""Tie the prediction engine together: project the coming week, grade the finished ones, publish.

The order here matters and is not arbitrary. Grading happens against the *locked* file, read back
from disk, before anything new is written. If the new projections were generated first and grading
read from memory, a change to the model would quietly rewrite history.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import duckdb
import pandas as pd

from nfl_pipeline.config import Settings, build_records_storage
from nfl_pipeline.contract import (
    SCHEMA_VERSION,
    AccuracyFile,
    GradedWeek,
    LedgerFile,
    PredictedPlayer,
    PredictionsFile,
    PredictionsIndex,
)
from nfl_pipeline.predict.features import POSITIONS, load_features
from nfl_pipeline.predict.kickoff import first_kickoff_utc, lock_state
from nfl_pipeline.predict.ledger import LEDGER_KEY as LEDGER_RECORD_KEY
from nfl_pipeline.predict.ledger import Ledger
from nfl_pipeline.predict.report import build_accuracy_file
from nfl_pipeline.predict.weekly import (
    grade_week,
    load_frozen,
    load_locked,
    lock_frozen,
    lock_week,
    predict_frozen,
    predict_week,
)
from nfl_pipeline.storage import Storage

logger = logging.getLogger("nfl_pipeline.predict.run")

PREDICTION_PREFIX = "data/v1/predictions"
ACCURACY_PREFIX = "data/v1/accuracy"
LEDGER_KEY = "data/v1/ledger.json"


class PredictionError(Exception):
    """Something was wrong enough that nothing should be published."""


@dataclass
class PredictionSummary:
    season: int
    predicted_week: int | None
    players_predicted: int
    locked: bool
    weeks_graded: int
    files_written: int = 0
    notes: list[str] = field(default_factory=list)


def next_week_to_predict(features: pd.DataFrame, season: int) -> int | None:
    """The earliest week of the season that has fixtures but no results yet.

    Using "earliest unplayed" rather than "latest played plus one" means a week that is partly
    finished is still the week being projected, which is what a reader visiting mid-week wants.
    """
    season_rows = features[features.season == season]
    unplayed = season_rows[season_rows.actual_ppr.isna()]
    if unplayed.empty:
        return None
    return int(unplayed.week.min())


def _player_details(warehouse: Path) -> pd.DataFrame:
    connection = duckdb.connect(str(warehouse), read_only=True)
    try:
        return connection.sql("select player_id, display_name from dim_player").df()
    finally:
        connection.close()


def _to_published(
    rows: pd.DataFrame,
    features: pd.DataFrame,
    names: pd.DataFrame,
    status: str,
    locked_at: str | None,
) -> pd.DataFrame:
    """Join the numbers to the names, teams and fixtures a reader needs to make sense of them."""
    context = features[
        ["player_id", "season", "week", "team", "opponent_team", "is_home", "injury_status"]
    ]
    joined = rows.merge(context, on=["player_id", "season", "week"], how="left").merge(
        names, on="player_id", how="left"
    )
    joined["display_name"] = joined.display_name.fillna(joined.player_id)
    joined["status"] = status
    joined["locked_at"] = locked_at
    return joined


def _write(storage: Storage, key: str, payload) -> None:
    storage.put_bytes(key, payload.model_dump_json(indent=2).encode("utf-8"))


def publish_ledger(
    storage: Storage, records: Storage, now: datetime, ledger_key: str = LEDGER_RECORD_KEY
) -> int:
    """Copy the ledger from the records store to the site. Returns how many entries it holds."""
    ledger = Ledger.load(records, ledger_key)
    _write(
        storage,
        LEDGER_KEY,
        LedgerFile(
            schema_version=SCHEMA_VERSION,
            generated_at=now.isoformat(timespec="seconds"),
            entries=ledger.entries,
        ),
    )
    return len(ledger.entries)


def publish_predictions(
    storage: Storage,
    published: pd.DataFrame,
    *,
    season: int,
    week: int,
    model_version: str,
    now: datetime,
) -> int:
    """One file per position, so the site fetches only what a page needs."""
    written = 0
    covered: list[str] = []
    for position in POSITIONS:
        rows = published[published.position_group == position]
        if rows.empty:
            continue
        players = [
            PredictedPlayer(
                player_id=row.player_id,
                name=row.display_name,
                team=row.team if isinstance(row.team, str) else "",
                opponent=row.opponent_team if isinstance(row.opponent_team, str) else "",
                is_home=bool(row.is_home),
                position=position,
                points=round(float(row.points), 2),
                low=round(float(row.low), 2),
                high=round(float(row.high), 2),
                probability_of_playing=round(float(row.probability_of_playing), 3),
                expected_points=round(float(row.expected_points), 2),
                injury_status=row.injury_status if isinstance(row.injury_status, str) else None,
                status=row.status,
                locked_at=row.locked_at,
            )
            for row in rows.sort_values("expected_points", ascending=False).itertuples()
        ]
        _write(
            storage,
            f"{PREDICTION_PREFIX}/{season}/{week}/{position}.json",
            PredictionsFile(
                schema_version=SCHEMA_VERSION,
                season=season,
                week=week,
                position=position,
                generated_at=now.isoformat(timespec="seconds"),
                model_version=model_version,
                players=players,
            ),
        )
        written += 1
        covered.append(position)

    # Written last, and only over positions that actually have a file, so the site is never
    # pointed at a week whose data is missing or half-written.
    if covered:
        row = published.iloc[0]
        _write(
            storage,
            f"{PREDICTION_PREFIX}/latest.json",
            PredictionsIndex(
                schema_version=SCHEMA_VERSION,
                generated_at=now.isoformat(timespec="seconds"),
                season=season,
                week=week,
                positions=covered,
                status=row.status,
                locked_at=row.locked_at,
            ),
        )
        written += 1
    return written


def grade_finished_weeks(features: pd.DataFrame, records: Storage, season: int) -> list[GradedWeek]:
    """Grade every locked week that now has results, reading each one back from disk."""
    graded: list[GradedWeek] = []
    for week in sorted(features[features.season == season].week.unique()):
        locked = load_locked(records, season, int(week))
        if locked is None or locked.locked_at is None:
            continue
        frozen = load_frozen(records, season, int(week))
        frozen_points = frozen.rows.set_index("player_id").points if frozen is not None else None
        result = grade_week(locked, features, frozen_points=frozen_points)
        if result is not None:
            graded.append(result)
    return graded


def _lock_due(warehouse: Path, season: int, week: int, now: datetime) -> bool:
    """True when this run should lock. Raises when a lock would not be, or cannot be shown to be,
    before kickoff."""
    try:
        kickoff = first_kickoff_utc(warehouse, season, week)
    except duckdb.Error as error:
        raise PredictionError(f"could not read the schedule to time the lock: {error}") from error
    state = lock_state(kickoff, now)
    if state == "unknown":
        raise PredictionError(
            f"{season} week {week} has no usable kickoff time, so a lock cannot be shown to be "
            "before kickoff. Nothing was locked or published."
        )
    if state == "missed":
        raise PredictionError(
            f"{season} week {week} was never locked and its first kickoff "
            f"({kickoff.isoformat()}) has passed or is under 30 minutes away. A forecast made now "
            "would not be a forecast. Nothing was locked or published; the week will go ungraded "
            "unless a person decides otherwise."
        )
    return state == "lock"


def _still_before_kickoff(warehouse: Path, season: int, week: int, now: datetime) -> bool:
    """Whether a forecast made now would still be one, by the same clock the lock uses."""
    try:
        kickoff = first_kickoff_utc(warehouse, season, week)
    except duckdb.Error:
        return False
    return lock_state(kickoff, now) == "lock"


def _require_projection_if_lock_is_near(
    warehouse: Path, season: int, now: datetime, summary: PredictionSummary
) -> None:
    """Nothing can be projected. That is only fine while the next kickoff is still far away.

    The roster for a new week is published a few days into it, so for a while after one week ends
    the feature store has no players for the next. Saying "every week has been played" and exiting 0
    in that gap would also hide the case that matters: a week about to kick off with nothing to
    lock. So once the lock window opens, or has passed, this raises.
    """
    try:
        upcoming = duckdb.connect(str(warehouse), read_only=True)
        try:
            row = upcoming.execute(
                "select min(week) from stg_schedules "
                "where season = ? and game_type = 'REG' and coalesce(is_final, false) = false",
                [season],
            ).fetchone()
        finally:
            upcoming.close()
    except duckdb.Error as error:
        raise PredictionError(
            f"could not read the schedule to find the next week: {error}"
        ) from error

    next_week = row[0] if row else None
    if next_week is None:
        summary.notes.append(f"every week of {season} has been played; nothing left to project")
        return
    kickoff = first_kickoff_utc(warehouse, season, int(next_week))
    state = lock_state(kickoff, now)
    if state == "wait":
        summary.notes.append(
            f"{season} week {next_week} cannot be projected yet (no players in the feature store, "
            "usually because its roster is not published); its kickoff is more than a day away"
        )
        return
    raise PredictionError(
        f"{season} week {next_week} is scheduled but no players could be projected for it, and its "
        f"first kickoff ({kickoff.isoformat() if kickoff else 'unknown'}) is within a day or has "
        "passed. The feature store has no rows for that week, usually because nflverse has not "
        "published its roster. Nothing was locked or published."
    )


def run_predictions(
    settings: Settings,
    storage: Storage,
    *,
    records: Storage | None = None,
    now: datetime,
    season: int | None = None,
    week: int | None = None,
    lock: bool = False,
    lock_when_due: bool = False,
) -> PredictionSummary:
    """`lock` forces a lock. `lock_when_due` is the unattended form: it locks only inside the window
    before the week's first kickoff, publishes an existing lock rather than recomputing it, and
    refuses outright once kickoff is too close or has passed."""
    warehouse = Path(settings.warehouse_path)
    if not warehouse.exists():
        raise PredictionError(f"warehouse not found: {warehouse} (run the dbt build first)")
    try:
        features = load_features(warehouse)
    except duckdb.Error as error:
        raise PredictionError(f"could not read the feature store: {error}") from error
    if features.empty:
        raise PredictionError("the feature store is empty")

    season = season or int(features.season.max())
    records = records if records is not None else build_records_storage(settings)

    # Grade first, from the locked files, before anything new is written.
    graded = grade_finished_weeks(features, records, season)
    summary = PredictionSummary(
        season=season,
        predicted_week=None,
        players_predicted=0,
        locked=False,
        weeks_graded=len(graded),
    )

    target = week if week is not None else next_week_to_predict(features, season)
    if target is None:
        if lock_when_due:
            _require_projection_if_lock_is_near(warehouse, season, now, summary)
        else:
            summary.notes.append(f"every week of {season} has been played; nothing left to project")
    else:
        existing = load_locked(records, season, target) if lock_when_due else None
        if existing is not None:
            # Already frozen. Publish exactly what was frozen; a fresh projection would differ.
            predictions = existing
            # A run that died between the two writes leaves the lock without its control.
            control_due = _still_before_kickoff(warehouse, season, target, now)
        else:
            if lock_when_due:
                lock = _lock_due(warehouse, season, target, now)
            try:
                predictions = predict_week(features, season, target)
            except ValueError as error:
                raise PredictionError(
                    f"could not project {season} week {target}: {error}"
                ) from error
            if lock:
                predictions = lock_week(predictions, records)
            control_due = lock
        if control_due and load_frozen(records, season, target) is None:
            try:
                lock_frozen(predict_frozen(features, predictions), records)
            except ValueError as error:
                raise PredictionError(
                    f"could not project {season} week {target} with the frozen model: {error}"
                ) from error
        published = _to_published(
            predictions.rows,
            features,
            _player_details(warehouse),
            status=predictions.status,
            locked_at=predictions.locked_at,
        )
        summary.predicted_week = target
        summary.players_predicted = len(published)
        summary.locked = predictions.locked_at is not None
        summary.files_written += publish_predictions(
            storage,
            published,
            season=season,
            week=target,
            model_version=predictions.model_version,
            now=now,
        )

    accuracy: AccuracyFile = build_accuracy_file(season, graded)
    _write(storage, f"{ACCURACY_PREFIX}/{season}.json", accuracy)
    summary.files_written += 1

    publish_ledger(storage, records, now, settings.ledger_key)
    summary.files_written += 1
    logger.info(
        "predictions: season %s, week %s, %d players, %d weeks graded, %d files",
        season,
        summary.predicted_week,
        summary.players_predicted,
        summary.weeks_graded,
        summary.files_written,
    )
    return summary
