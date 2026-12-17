# Dependencies held back, and why

Dependabot proposes updates weekly. These are the ones that are not applied, each with the condition
for removing it. Nothing here is ignored without a reason written down.

| Item | State | Why | Remove when |
|---|---|---|---|
| TypeScript 7 | **split**: 6.0.x for the tools, 7.0.x for the type-check | The npm package for TS 7 has no programmatic API yet (only the `tsc` command), and `typescript-eslint` and Next both need that API. `typescript-eslint` supports `>=4.8.4 <6.1.0`, so `typescript` is held at `~6.0.3`. The `typecheck` script runs the native TS 7 compiler, installed as the `typescript-native` alias, which checks the project in about 6 seconds. A planted type error was seen to fail it | typescript-eslint supports TS 7 (tracked at typescript-eslint#10940); then drop the alias and move `typescript` to 7 |
| `@types/node` 26 | held at 24 (Dependabot ignores majors) | The types should match the Node the site builds with (22 in CI, 24 locally), not run ahead of it | the build moves to a newer Node |
| ESLint 10 | **applied**, with a wrapper | `eslint-plugin-react` 7.37.5, bundled by `eslint-config-next`, calls `context.getFilename()`, which ESLint 10 removed. `web/eslint.config.mjs` wraps the Next configs in `fixupConfigRules` from `@eslint/compat`, which restores it. Checked by planting a conditional hook, a missing `key` and an unused variable: all still reported | `eslint-config-next` ships a plugin that supports ESLint 10; then delete the wrapper |
| Next.js 16.5 | **held at 16.4.6** (and `eslint-config-next` with it) | 16.4.6 closes the advisories that cover 16.4.4 and earlier, and Next refuses to build a vulnerable version. 16.5.1 was tried on 2026-12-14 and, built on Windows, left the page blank after about 1 link click in 5 in the e2e suite. On Windows both versions write the per-page prefetch files as nested folders (`__next.rankings/$d$position/__PAGE__.txt`) while the browser asks for the dotted name (`__next.rankings.$d$position.__PAGE__.txt`), so those requests 404. 16.4.6 then falls back to `index.txt` and works; the 16.5.1 build did not write the `__next._full.txt` fallback, and pages went blank. The live site, built on Linux in CI, serves the dotted names, so it is not known whether a Linux build of 16.5.1 has the problem. The e2e suite retries twice in CI, which can hide a failure that happens 1 time in 5 | a 16.5 release passes the e2e suite with `--retries 0 --repeat-each 10` on the link-click tests, built on the same OS as CI |
| Python 3.13 and later in the Docker image | **held at 3.12** (Dependabot ignores minor and major bumps of the `python` base image) | The lockfiles are generated for Python 3.12, and the laptop runs 3.12 to match the image. A base image bump on its own, such as Dependabot's 3.15-slim proposal (PR 53, closed 2026-12-16), would install packages locked for 3.12 on another Python, or fail to install them | a deliberate move: regenerate both lockfiles for the new version, move the laptop `.venv` and CI to it, and change the Dockerfile in the same pull request |
| `minimatch` 10 under ESLint | **overridden to 11.0.12** in `web/package.json` (`"minimatch@^10": "11.0.12"`) | `eslint` 10.12.0, `@eslint/config-array` and `@typescript-eslint/typescript-estree` ask for `minimatch` 10, and every 10.x is covered by GHSA-c859-jr93-m5j4 (`escape()` output matches more or less than its input; fixed in 11.0.8) and GHSA-g3hv-75wg-m249 (denial of service; fixed in 11.0.1), Dependabot alerts 26 and 28. 11.0.6 to 11.0.9 have GHSA-3924-r96c-gp9w (fixed in 11.0.10). Lint tooling only, not shipped. 11.0.12 was the newest release at least a week old when installed on 2026-12-17 (`npm install --before=2026-12-10`); it adds `@isaacs/nonrecursive-glob-match` 1.1.0. Checked: `npm audit signatures` passed, lint still reports a planted conditional hook, missing `key` and unused variable, and still skips `.next` and `out-e2e` | `eslint` and `typescript-eslint` depend on `minimatch` 11.0.10 or later themselves; then delete the override |
| `braces` advisory GHSA-vfj7-8cjw-p6xm | **accepted**, no fix exists; GitHub auto-dismissed its alert as dev-only | Stack overflow from deeply nested brace patterns (a crash, not code execution). The advisory lists no patched version and 3.0.3 is the latest release. It is reached only through the lint toolchain (`eslint-config-next` > `@next/eslint-plugin-next` > `fast-glob` > `micromatch` > `braces`), which runs on this repository's own files and is not part of the shipped site. `npm audit --omit=dev` reports 0 vulnerabilities | `braces` publishes a patched release. Do not run `npm audit fix --force`: it "fixes" this by downgrading `eslint-config-next` two major versions |

CI runs `npm audit --omit=dev --audit-level=high` on every change, so a high-severity advisory in anything the
site ships fails the build. That is the check that would have caught the `next/og` advisory (fixed in Next
16.3.6) before it reached a deploy.

## Python lockfiles

`requirements.txt` (what the Docker image installs) and `requirements-dev.txt` (the same plus the test
tools, for CI and the laptop) pin every Python package, including indirect ones, to an exact version with
its hash. `pyproject.toml` keeps the ranges the code supports; the lockfiles say what actually runs. Both
are generated by `uv pip compile` for Python 3.12, the image's version; the exact command is at the top
of each file. CI installs from `requirements-dev.txt`, then runs `pip check`, which fails if
`pyproject.toml` asks for something the lockfile does not provide.

Why: until 2026-12-15 nothing was locked. The image installed the newest DuckDB (2.0.1) while the laptop
had 1.5.6, and 1.5.6 cannot read a database file written by 2.0.1, so the weekly experiment session could
not open the warehouse snapshot. DuckDB failed loudly; NumPy, SciPy or LightGBM drifting would have
changed numbers without any error. The laptop also moved from Python 3.11 to 3.12, because the newest
NumPy, SciPy and scikit-learn no longer support 3.11 and the laptop could not otherwise match the image.

Dependabot's routine version updates for pip are off (`open-pull-requests-limit: 0`); its security
updates still open. It edits one pinned line of a uv-compiled file without re-resolving the rest, so it
cannot see the limits other packages set. Its first five proposals (PRs 75 to 79, 2026-12-17) all failed
to install: deepdiff 9, protobuf 7 and agate 1.14 break limits in dbt-common and dbt-adapters,
more-itertools 11 breaks one in metricflow, and python-dateutil 3 added a dependency (`tzdata`) that the
edit left out of the hashed file.

To move Python packages, regenerate both files with the command in each header plus `--upgrade` (or
`--upgrade-package <name>` for one package), runtime file first, then open one pull request. uv resolves
against every package's limits, and CI installs the result and runs the tests. A security alert that
Dependabot cannot fix this way is fixed the same way.

## Docker base image

The `Dockerfile` pulls the official `python:3.12-slim` image from its Amazon ECR Public mirror,
`public.ecr.aws/docker/library/python`, pinned by digest. Docker Hub refused CI's anonymous pull of the same
image twice in December 2026 (401 "incorrect username or password" on PR 74), and when that happens no pull
request can pass and nothing can deploy. ECR Public serves the official images Docker publishes; on
2026-12-17 both registries returned the same digest for `3.12-slim` (`sha256:5b5fe805...15016`,
Python 3.12.16, built 2026-11-24), so the image is the same one, fetched from somewhere else.

The digest pin means the base image changes only through a pull request that CI has tested, not whenever
the tag moves. Dependabot proposes the new digest when the `3.12-slim` tag is rebuilt, and its Python
minor and major hold above applies to the image under its ECR Public name, `docker/library/python`.

Pinned GitHub Actions are updated by Dependabot as full commit SHAs with the version in a comment.
