"""The candidates that have been proposed, as code.

Every entry here is a hypothesis someone could be wrong about, written so the harness can settle it.
A candidate stays in this file after it is rejected: the code is the record of what was tried, and
deleting it would invite proposing the same thing again next month.

Adding one is the whole of Claude's job in the weekly loop. Read the failure report, write a
function, register it here, run it. The gate decides.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from nfl_pipeline.predict.candidates import Candidate


def _form_versus_baseline(features: pd.DataFrame) -> pd.DataFrame:
    """How a player's last three games compare with his own season, as a ratio.

    The model already sees both numbers. The hypothesis is that it does not easily see the
    *relationship* between them: gradient boosting splits on thresholds, so "scoring 1.4 times his
    own average" is awkward to express, while "scoring 14 points" is trivial. A ratio states it
    directly and is the kind of derived feature that has worked in published LLM feature
    engineering.

    Guarded against a zero denominator, which is common: plenty of players have a season average of
    zero, and dividing by it would hand the model an infinity to split on.
    """
    baseline = features.ppr_season_avg.fillna(features.ppr_mean10)
    recent = features.ppr_mean3.fillna(features.ppr_mean5)
    ratio = np.where(baseline > 0.5, recent / baseline.where(baseline > 0.5), np.nan)
    return features.assign(form_versus_baseline=ratio)


FORM_VERSUS_BASELINE = Candidate(
    name="form_versus_baseline",
    hypothesis=(
        "The model sees recent form and season average as separate numbers but cannot easily "
        "express their ratio, because trees split on thresholds. Stating 'hot or cold relative to "
        "himself' directly should help more than either number alone."
    ),
    adds=("form_versus_baseline",),
    build=_form_versus_baseline,
)


LEAGUE_TEAM_TOTAL = 22.0


def _form_scaled_by_team_total(features: pd.DataFrame) -> pd.DataFrame:
    """Recent scoring multiplied by this week's implied team total, over a typical team total.

    The model sees both numbers, but ridge adds them and the trees split on each one separately,
    so neither states that a player's points move in proportion to his team's points. Missing
    when either input is missing, so it never invents a value.
    """
    recent = features.ppr_mean5.fillna(features.ppr_mean10)
    scaled = recent * features.implied_team_total / LEAGUE_TEAM_TOTAL
    return features.assign(form_scaled_by_team_total=scaled.astype("float64"))


FORM_SCALED_BY_TEAM_TOTAL = Candidate(
    name="form_scaled_by_team_total",
    hypothesis=(
        "A player's points rise and fall with his team's points, so his recent average times this "
        "week's implied team total, over a typical 22, should predict better than the two numbers "
        "side by side. I expect it to help quarterbacks most and wide receivers and tight ends, "
        "where the model trailed the baseline in week 14, a little."
    ),
    adds=("form_scaled_by_team_total",),
    build=_form_scaled_by_team_total,
)


REGISTRY: dict[str, Candidate] = {
    FORM_VERSUS_BASELINE.name: FORM_VERSUS_BASELINE,
    FORM_SCALED_BY_TEAM_TOTAL.name: FORM_SCALED_BY_TEAM_TOTAL,
}
