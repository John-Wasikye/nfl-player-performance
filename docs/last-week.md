# Where the model missed: 2026 week 14

243 graded player-games. Average error 5.340 against 5.442 for the best simple baseline (margin +0.102).

## By position

| position_group | players | model | baseline | margin |
|---|---|---|---|---|
| K | 30 | 3.81 | 4.00 | 0.20 |
| QB | 32 | 8.18 | 8.44 | 0.26 |
| RB | 52 | 5.01 | 5.40 | 0.39 |
| TE | 36 | 4.27 | 4.07 | -0.20 |
| WR | 93 | 5.46 | 5.43 | -0.03 |

## By how much the player had recently been scoring

| tier | players | model | baseline | margin |
|---|---|---|---|---|
| 4-8 | 96 | 4.81 | 4.76 | -0.05 |
| 8-13 | 88 | 4.91 | 5.09 | 0.18 |
| 13+ | 59 | 6.83 | 7.07 | 0.24 |

## The ten biggest misses

Individually these are mostly noise: a single game is not evidence. They are here to
read for a *pattern*, and a pattern is only worth proposing if it can be written as a
feature that would have been computable before kickoff.

| player | pos | projected | actual | error |
|---|---|---|---|---|
| Jaxon Smith-Njigba | WR | 17.78 | 42.10 | 24.32 |
| Spencer Rattler | QB | 8.78 | 30.88 | 22.10 |
| Justin Herbert | QB | 12.00 | 32.58 | 20.58 |
| Quentin Johnston | WR | 5.13 | 24.60 | 19.47 |
| Anthony Richardson | QB | 7.21 | 26.50 | 19.29 |
| Tommy Tremble | TE | 7.17 | 25.70 | 18.53 |
| Chuba Hubbard | RB | 21.02 | 39.50 | 18.48 |
| Jameson Williams | WR | 13.18 | 31.50 | 18.32 |
| Ted Hurst III | WR | 7.74 | 25.50 | 17.76 |
| Josh Allen | QB | 17.50 | 35.14 | 17.64 |

## What has not been tried

Datasets in the warehouse that no feature currently uses:
  - fct_player_week_advanced: yards before/after contact, pressure rate, play-action and motion
    rates, screen and no-huddle rates
  - stg_ngs: separation, cushion, air-yards share, time to throw, stacked-box rate
  - stg_participation: personnel groupings and who was on the field (TRAINING ONLY - it is a
    post-season release and can never be available for a live week)
  - depth_charts: listed role, which is not the same as snap share

## The bar

A candidate ships only if it beats the champion by more than 0.05 mean absolute error
on a walk-forward replay and keeps interval coverage between 0.75 and 0.85. Most will
not. The research already ruled out adaptive weights, per-player bias correction and
role-change heuristics, so do not propose those again; they are in the ledger.