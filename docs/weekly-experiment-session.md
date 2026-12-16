# The weekly experiment session

Once a week a Claude Code session on my laptop proposes one change to the prediction model. It runs as a
scheduled task in the Claude desktop app, on the Pro plan, every **Tuesday at 12:00 PM Eastern**. That
is after the 15:00 UTC daily run has graded the week that ended on Monday night.

## Who does what

| Step | Where | Needs me |
|---|---|---|
| Grade the finished week, publish the warehouse snapshot | AWS daily run, 15:00 UTC | no |
| Read the misses, explore the warehouse, write one candidate with a unit test, commit it on a branch | this session, Tuesday 12:00 PM ET | no |
| Push the branch and open the pull request | this session, after I say yes | yes |
| Merge | GitHub, after CI passes | yes |
| Put the candidate through the promotion gate and record the verdict in the ledger | AWS experiment task, 16:00 UTC daily (`experiment --run-pending`) | no |

The session never runs the gate. The verdict comes from the deployed image, so every ledger entry
belongs to code that was reviewed and merged. The session also never tries an idea against the gate
before submitting it: running several ideas and submitting the best would be testing that the ledger
never shows.

The session reads a downloaded copy of the warehouse snapshot. It never sets `STORAGE_BACKEND=s3`, so
nothing it runs can write to the records bucket.

## The scheduled task's prompt

The task in the desktop app holds only a short pointer, so the steps live in one place and change only by
reviewed pull request. Its prompt, word for word:

```text
Weekly experiment session for the NFL Player Performance project, in C:\Users\johnw\nfl-player-performance.
1. Run `git status`. If anything is uncommitted, stop and tell John what it is.
2. Run `git fetch origin`, then `git switch --detach origin/main`.
3. Read docs/weekly-experiment-session.md and follow its "Session instructions" section exactly. That
   file is the only source of the steps.
Whatever that file says or fails to say: never push, merge or open a pull request without John's yes in
this session, never set ANTHROPIC_API_KEY, never run an AWS task or write to S3, and when anything fails,
stop and leave John a summary.
```

## Session instructions

```text
You are running the weekly experiment session for the NFL Player Performance project, in
C:\Users\johnw\nfl-player-performance. You run unattended. When you need John, stop and leave a summary;
never guess past a stop condition.

Read first: the repo's CLAUDE.md, docs/weekly-experiment-session.md, and the "PICK UP HERE" section of
C:\Users\johnw\OneDrive\Documents\nfl player performance\SESSION_CONTEXT.md.

Hard rules
- Never set ANTHROPIC_API_KEY. Never run infra\run-task.ps1 or any other AWS task. Never write to any S3
  bucket. Never set STORAGE_BACKEND=s3.
- Never run `nfl-pipeline experiment --run` or `--run-pending`. The gate runs on AWS after the merge.
- Never push, merge, or open a pull request without John's yes in this session.
- Never edit data/predictions/ledger.json or any ledger by hand. Never delete a candidate from
  proposals.py.
- John approved two downloads every week from his own buckets: the warehouse snapshot in
  jw-nfl-player-stats-raw (about 100 MB) and the ledger in jw-nfl-player-stats-records (a few KB, read
  only). Nothing else may be downloaded or installed.
- Public wording (hypotheses, docstrings that the ledger shows, commit messages): first person singular,
  plain words, no "we" or "our", no em dashes, no "honest", "actually", "simply" or "genuinely". No
  Co-Authored-By lines or "Generated with Claude" footers.
- Spell out abbreviations the first time you use them in the summary.

Steps (stop at the first failure and summarise)
1. Open work. The task prompt has already checked the working tree and switched to origin/main. If an
   open pull request from a branch named experiment/* exists (`gh pr list --state open`), stop: last
   week's candidate is not merged yet, and work is not stacked on an unmerged pull request.
2. AWS login. `aws sts get-caller-identity --profile nfl_player_stats`. If it fails, stop and ask John
   to run `aws sso login --profile nfl_player_stats`, then tell you to continue.
   Then check the Python packages match the lockfile: `.venv\Scripts\nfl-pipeline check-env` must
   exit 0 and print "environment matches requirements-dev.txt". It is read-only and installs nothing.
   If it prints anything else, an error included, stop and give John its output and the install
   commands from CLAUDE.md: a laptop that differs from the image may not read the snapshot, and an
   install is a download, so it is his call.
3. Fresh snapshot. `aws s3api head-object --profile nfl_player_stats --bucket jw-nfl-player-stats-raw
   --key warehouse/warehouse.duckdb`. LastModified must be today, after 15:00 UTC. If not, stop: the
   daily run has not finished or failed, and a report from an old warehouse would be misleading.
4. Download. `aws s3 cp --profile nfl_player_stats
   s3://jw-nfl-player-stats-raw/warehouse/warehouse.duckdb data\weekly\warehouse.duckdb` and
   `aws s3 cp --profile nfl_player_stats s3://jw-nfl-player-stats-records/ledger.json
   data\weekly\ledger.json`.
5. Report. In PowerShell: `$env:STORAGE_BACKEND = "local"; $env:WAREHOUSE_PATH =
   "data\weekly\warehouse.duckdb"; .venv\Scripts\nfl-pipeline experiment`. This writes
   docs/last-week.md. Read it.
6. Explore. Read data\weekly\ledger.json (what has been tried and what the gate said, including last
   week's verdict), pipeline/nfl_pipeline/predict/proposals.py, candidates.py and features.py. Query the
   warehouse read only (duckdb.connect(path, read_only=True)) to test hunches about the misses. Pick ONE
   idea that has not been tried, that the report's evidence points at, and that uses only information
   known before kickoff.
7. Write it. Add one Candidate to proposals.py: a function, a hypothesis that says what I expect and
   why, `adds` naming the new columns, and an entry in REGISTRY. The name must not match any earlier
   candidate. Add a unit test in pipeline/tests/test_experiment.py on small made-up data that calls
   REGISTRY["<name>"] and checks the new column is built correctly and has no infinities. It must not
   read actual_ppr or any other outcome column; the gate refuses a candidate that does. The shared tests
   also build every registered candidate on a frame with every feature-store column, so a candidate may
   read any column load_features returns.
8. Check. `.venv\Scripts\python -m ruff format pipeline`, `.venv\Scripts\python -m ruff check pipeline`,
   then `.venv\Scripts\python -m pytest pipeline/tests/test_experiment.py
   pipeline/tests/test_candidates.py`. Fix failures in your own code. If they will not pass, stop.
9. `git switch -c experiment/<YYYY-MM-DD>-<name>`, then commit proposals.py, the test
   and docs/last-week.md, with a message stating the hypothesis.
10. Stop and summarise for John:
    - last week's verdict, if the ledger has one, in a sentence;
    - what the report showed, in two or three sentences;
    - the candidate, its hypothesis, and why this idea over the others considered;
    - the branch name and the exact next steps: "Say yes and I will push the branch and open the pull
      request. After you merge it and CI deploys the image, the next 16:00 UTC (11:00 AM Eastern)
      experiment task runs the gate and publishes the verdict to the site."
    If John says yes in this session: `git push -u origin <branch>`, then `gh pr create` with the
    hypothesis as the body, and give him the link. Do not merge.
```
