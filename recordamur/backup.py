"""
Copy a memory while it is in use.

Copying the file by hand can miss the latest saves, because SQLite keeps them in
a second file (`-wal`) until it folds them in. This asks SQLite for the copy, checks
it, and only then gives it its final name, so a file at that name is a whole one.
"""
from __future__ import annotations

import os
import shutil
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime
from pathlib import Path


def default_target(db: Path, folder: Path | None = None) -> Path:
    """A dated name in `backups`, beside the memory, or in the folder given."""
    return (folder or db.parent / "backups") / f"{db.stem}-{datetime.now():%Y-%m-%d-%H%M%S}.db"


def _put(tmp: Path, target: Path) -> None:
    """Give a finished file its name, unless something already has it."""
    with open(tmp, "rb+") as f:
        os.fsync(f.fileno())
    try:
        os.link(tmp, target)   # unlike a rename, this never replaces a file
    except FileExistsError:
        raise ValueError(f"{target} already exists. Backups never replace a file.") from None
    except OSError:            # some drives have no hard links
        if target.exists():
            raise ValueError(f"{target} already exists. Backups never replace a file.") from None
        os.replace(tmp, target)


def _temp(folder: Path) -> Path:
    fd, name = tempfile.mkstemp(dir=folder, prefix=".backup-")   # created owner-only
    os.close(fd)
    return Path(name)


def backup(db: Path, target: Path | None = None, beside: Path | None = None) -> tuple[Path, int]:
    """
    Copy the memory at db and return where the copy is and how many facts it holds.

    target may be a file or an existing folder. beside is a second file to keep with it,
    such as the team's list of people; it is saved under the copy's own name.
    """
    db = Path(db)
    if not db.is_file():
        raise ValueError(f"There is no memory at {db}.")
    target = Path(target).expanduser() if target else default_target(db)
    if target.is_dir():
        target = default_target(db, target)
    second = target.with_suffix("".join(beside.suffixes[-2:])) if beside and beside.is_file() else None
    for path in (target, second):
        if path and path.exists():
            raise ValueError(f"{path} already exists. Backups never replace a file.")
    target.parent.mkdir(parents=True, exist_ok=True)

    tmp = _temp(target.parent)
    tmp2 = _temp(target.parent) if second else None
    try:
        with closing(sqlite3.connect(db, timeout=30)) as source, closing(sqlite3.connect(tmp)) as copy:
            source.backup(copy)
            copy.execute("PRAGMA journal_mode=DELETE")   # one file, with nothing beside it
            if copy.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError(f"The copy of {db} is damaged, so it was not kept. The memory itself may be damaged.")
            facts = copy.execute("SELECT count(*) FROM nodes WHERE superseded_at IS NULL").fetchone()[0]
        if tmp2:
            shutil.copyfile(beside, tmp2)
            _put(tmp2, second)
        _put(tmp, target)
    except sqlite3.DatabaseError as e:
        raise ValueError(f"{db} could not be backed up: {e}") from None
    finally:
        for path in (tmp, tmp2):
            if path:
                path.unlink(missing_ok=True)
    return target, facts
