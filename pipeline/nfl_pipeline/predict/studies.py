"""The research studies run before the ledger existed, recorded in it after the fact.

Studies A to I (research/a_*.py to research/i_*.py, written up in sections 5.1 to 5.14 of
docs/prediction-research.md) came before the promotion gate, so none of them raced a champion
against a challenger. They still decided what went into the model, and a ledger that starts at J
reads as if nothing was tried before it. There was no study C.

Each one keeps the date it was run, so the ledger can be read in the order things happened, and is
marked "research" so the site says it was added later and shows no scores.
"""

from __future__ import annotations

from nfl_pipeline.contract import LedgerEntry
from nfl_pipeline.predict.ledger import Ledger

RUN_ON = "2026-09-18"

STUDIES: list[dict] = [
    {
        "entry_id": "2026-a-home-field-advantage",
        "hypothesis": "Players score more at home, and some stadiums are loud enough to hurt "
        "visiting offenses more than others.",
        "change": "Measure home-field advantage by position, and test whether stadium effects "
        "repeat from one set of seasons to the next.",
        "promoted": True,
        "reason": "Players scored 0.53 more points per game at home (SE 0.10), about 5%, and "
        "quarterbacks about 8%. Stadium effects did not repeat: visiting false-start rates "
        "correlated +0.11 between 2021-23 and 2024-25. The model has a home flag and no stadium "
        "reputations. (Research section 5.1)",
    },
    {
        "entry_id": "2026-b-skill-luck-and-touchdowns",
        "hypothesis": "Usage repeats from season to season, while efficiency and touchdowns are "
        "mostly luck.",
        "change": "Measure year-to-year stability of usage, efficiency and touchdown rates, and "
        "how well past touchdowns predict the next game.",
        "promoted": True,
        "reason": "Usage repeated far more than efficiency or touchdowns: wide receiver target "
        "share 0.70, yards per target 0.28, touchdown rate 0.12. The best touchdown predictor "
        "explained about 5% of the next game. The model leans on recent usage. "
        "(Research sections 5.2, 5.3 and 5.6)",
    },
    {
        "entry_id": "2026-d-game-context-weather-and-teammates",
        "hypothesis": "Game context, the opponent, weather and injury tags improve projections "
        "beyond a player's own history.",
        "change": "Add each group of features in turn to LightGBM trained on 2021-23 and tested "
        "on 2024-25, and measure weather, game script and teammate effects on their own.",
        "promoted": True,
        "reason": "History and usage took average error from 5.670 to 5.457. Game context took "
        "off another 0.018, and the opponent, weather and injury tags added nothing measurable. "
        "Wind of 15 mph or more cost about 4.8 points per game, and losing a top receiver "
        "shifted about 1.5 targets to teammates, but at this data size neither moved the error. "
        "All of these groups are in the model. (Research sections 5.4, 5.7, 5.8 and 5.9)",
    },
    {
        "entry_id": "2026-e-model-families-and-ranges",
        "hypothesis": "A more complex model beats a plain recent average, and corrected ranges "
        "cover close to 80% of outcomes.",
        "change": "Compare ridge regression, LightGBM and their average, and correct the 80% "
        "ranges with split conformal prediction.",
        "promoted": True,
        "reason": "Ridge 5.480, LightGBM 5.440 and their average 5.441, against 5.670 for the "
        "recent average. The ranges covered 77.2% raw and 79.7% after the correction. The model "
        "is the average of the two, with corrected ranges. (Research section 5.5)",
    },
    {
        "entry_id": "2026-f-weekly-learning",
        "hypothesis": "A model that updates every week pulls further ahead of one frozen before "
        "the season.",
        "change": "Replay 2024 and 2025 one week at a time: frozen, retrained weekly, weekly with "
        "bias correction, and weekly with adaptive ensemble weights.",
        "promoted": True,
        "reason": "Weekly retraining helped by 0.037 (about 0.7%) and the gap did not grow over "
        "the season. Adaptive weights made it worse. I kept weekly retraining and nothing that "
        "adjusts itself from recent errors. (Research section 5.11)",
    },
    {
        "entry_id": "2026-g-player-level-learning",
        "hypothesis": "Learning each player's own over or under performance, or spotting role "
        "changes, makes projections better.",
        "change": "Add a shrunk per-player bias, role-change detection, and both, on the same "
        "weekly replay.",
        "promoted": False,
        "reason": "Every version was worse: bias 5.507, role change 5.546, both 5.634, against "
        "5.446. Even perfect hindsight about each player's bias would gain only 0.17 (about 3%). "
        "(Research section 5.12)",
    },
    {
        "entry_id": "2026-h-where-the-model-fails",
        "hypothesis": "The error is concentrated in situations I can name before kickoff, so a "
        "layer aimed at them would help.",
        "change": "Split the error by situations known before kickoff: volatile scoring, returning "
        "from a missed week, usage shifts, Questionable tags, thin history and new teams.",
        "promoted": False,
        "reason": "Each situation carried about its own share of the error, so there was nothing "
        "to aim a layer at, and I built none. Knowing every player's true season average in "
        "advance would only take the error from 5.445 to 5.074. (Research section 5.13)",
    },
    {
        "entry_id": "2026-i-injury-report-text",
        "hypothesis": "The injury description on the report improves the chance-of-playing call "
        "for Questionable players.",
        "change": "Add injury type from the report text to a model built on practice status, "
        "position and player history (2,347 Questionable player-weeks).",
        "promoted": False,
        "reason": "The text made it slightly worse: AUC 0.672 without it, 0.663 with it. Practice "
        "status already carries what the body part says. Questionable players played 63% of the "
        "time. (Research sections 5.10 and 5.14)",
    },
]


def study_entries() -> list[LedgerEntry]:
    return [
        LedgerEntry(
            proposed_at=RUN_ON,
            champion_score=None,
            challenger_score=None,
            improvement=None,
            metric="research",
            **study,
        )
        for study in STUDIES
    ]


def add_studies(ledger: Ledger) -> list[str]:
    """Append the studies the ledger does not have yet. Returns the ids added.

    Safe to run again: a study already recorded is left as it is, never rewritten.
    """
    present = {e.entry_id for e in ledger.entries}
    added = []
    for entry in study_entries():
        if entry.entry_id not in present:
            ledger.append(entry)
            added.append(entry.entry_id)
    return added
