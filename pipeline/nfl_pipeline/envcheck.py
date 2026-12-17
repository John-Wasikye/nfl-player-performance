"""Does the running Python environment match a lockfile?

Read-only: it compares the installed distributions against the pinned versions and installs nothing.
The weekly experiment session runs it before downloading the warehouse snapshot, because a laptop on
different packages from the image may not read the file the image wrote (DuckDB 1.5.6 could not read
2.0.1's).

Hashes are not rechecked here. They were checked when the packages were installed from the lockfile;
what can drift afterwards is the set of versions, and that is what this compares.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path

from packaging.markers import Marker
from packaging.utils import canonicalize_name

# The project itself is installed from the working tree with --no-deps, so it is never in the lock.
# The installers are environment tooling that some environments ship with, not dependencies.
NOT_LOCKED = frozenset({"nfl-player-performance", "pip", "setuptools", "wheel"})

_PIN = re.compile(
    r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)==(?P<version>[^\s;\\]+)\s*(?:;(?P<marker>[^\\]+))?"
)


@dataclass
class EnvCheck:
    expected: int
    missing: list[str] = field(default_factory=list)
    wrong_version: list[str] = field(default_factory=list)
    unexpected: list[str] = field(default_factory=list)

    @property
    def matches(self) -> bool:
        return not (self.missing or self.wrong_version or self.unexpected)


def locked_versions(lockfile: Path, environment: Mapping[str, str] | None = None) -> dict[str, str]:
    """The pins that apply to this interpreter and platform, by canonical name."""
    pins: dict[str, str] = {}
    for line in Path(lockfile).read_text(encoding="utf-8").splitlines():
        match = _PIN.match(line)
        if match is None:
            continue
        marker = match.group("marker")
        if marker and not Marker(marker.strip()).evaluate(environment):
            continue
        pins[canonicalize_name(match.group("name"))] = match.group("version")
    return pins


def installed_versions() -> dict[str, str]:
    return {
        canonicalize_name(d.metadata["Name"]): d.version
        for d in metadata.distributions()
        if d.metadata["Name"]
    }


def compare(locked: Mapping[str, str], installed: Mapping[str, str]) -> EnvCheck:
    check = EnvCheck(expected=len(locked))
    for name, version in sorted(locked.items()):
        have = installed.get(name)
        if have is None:
            check.missing.append(f"{name}=={version}")
        elif have != version:
            check.wrong_version.append(f"{name}: locked {version}, installed {have}")
    for name, version in sorted(installed.items()):
        if name not in locked and name not in NOT_LOCKED:
            check.unexpected.append(f"{name}=={version}")
    return check


def describe(check: EnvCheck, lockfile: str) -> Iterable[str]:
    if check.matches:
        yield f"environment matches {lockfile} ({check.expected} packages)"
        return
    yield f"environment does not match {lockfile}"
    for label, rows in (
        ("missing", check.missing),
        ("different version", check.wrong_version),
        ("not in the lockfile", check.unexpected),
    ):
        for row in rows:
            yield f"  {label}: {row}"
