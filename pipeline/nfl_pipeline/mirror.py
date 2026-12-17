"""Copy the records out of the records bucket into the repository.

S3 holds the authoritative copy of every locked week and of the ledger, under Object Lock. Git holds
the published copy, which a reader can check without trusting AWS or me. This module brings the
second up to date with the first, and it refuses anything a record must never do:

- A locked week already in git must match S3 byte for byte. A difference means one of the two copies
  was changed after the fact, so nothing is written and the run fails.
- The ledger only grows. Every entry git already has must still be in S3, unchanged and in the same
  order. Anything else fails the run the same way.

Every check runs before the first write, so a refused run leaves the repository as it was.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from nfl_pipeline.predict.ledger import LEDGER_KEY
from nfl_pipeline.storage import Storage

LOCK_KEY = re.compile(r"^\d{4}/(frozen/)?week_\d{2}\.json$")


class MirrorConflict(Exception):
    """The two copies disagree in a way a record never may."""


@dataclass
class MirrorResult:
    added: list[str] = field(default_factory=list)
    ledger_updated: bool = False
    ledger_entries_added: list[str] = field(default_factory=list)
    unchanged: int = 0
    ignored: list[str] = field(default_factory=list)
    only_in_git: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.added or self.ledger_updated)


def _entries(raw: bytes) -> list[dict]:
    return json.loads(raw.decode("utf-8"))["entries"]


def _check_ledger(source_raw: bytes, dest_raw: bytes | None) -> list[str]:
    """The ids S3 has beyond git's, after checking git's entries are an unchanged prefix."""
    source = _entries(source_raw)
    if dest_raw is None:
        return [entry["entry_id"] for entry in source]
    dest = _entries(dest_raw)
    if len(source) < len(dest):
        raise MirrorConflict(
            f"the ledger in S3 has {len(source)} entries and git has {len(dest)}. "
            "The ledger only grows, so one copy was changed."
        )
    for position, (in_git, in_s3) in enumerate(zip(dest, source[: len(dest)], strict=True)):
        if in_git != in_s3:
            raise MirrorConflict(
                f"ledger entry {position + 1} differs: git has {in_git.get('entry_id')!r}, "
                f"S3 has {in_s3.get('entry_id')!r}. A recorded verdict never changes."
            )
    return [entry["entry_id"] for entry in source[len(dest) :]]


def mirror_records(source: Storage, dest: Storage, ledger_key: str = LEDGER_KEY) -> MirrorResult:
    """Bring `dest` (the repository) up to date with `source` (the records bucket)."""
    result = MirrorResult()
    writes: dict[str, bytes] = {}

    source_keys = source.list_keys("")
    for key in source_keys:
        if key == ledger_key:
            continue
        if not LOCK_KEY.match(key):
            result.ignored.append(key)
            continue
        data = source.get_bytes(key)
        if data is None:
            raise MirrorConflict(f"{key} was listed in S3 but could not be read")
        existing = dest.get_bytes(key)
        if existing is None:
            writes[key] = data
        elif existing == data:
            result.unchanged += 1
        else:
            raise MirrorConflict(
                f"{key} in git differs from the locked copy in S3. A locked week never changes."
            )

    source_ledger = source.get_bytes(ledger_key)
    if source_ledger is not None:
        dest_ledger = dest.get_bytes(ledger_key)
        new_ids = _check_ledger(source_ledger, dest_ledger)
        if new_ids or (dest_ledger is not None and dest_ledger != source_ledger):
            writes[ledger_key] = source_ledger
        result.ledger_entries_added = new_ids

    in_source = set(source_keys)
    result.only_in_git = [
        key for key in dest.list_keys("") if LOCK_KEY.match(key) and key not in in_source
    ]

    for key, data in sorted(writes.items()):
        if key == ledger_key:
            dest.put_bytes(key, data)
            result.ledger_updated = True
        else:
            if not dest.put_bytes_if_absent(key, data):
                raise MirrorConflict(f"{key} appeared in git while the mirror was running")
            result.added.append(key)
    return result
