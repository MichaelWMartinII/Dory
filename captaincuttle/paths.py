"""
Where Captain Cuttle keeps its files, and how it reads its settings.

Captain Cuttle was called Dory until version 2.0. Anyone who used it then has
their memories in ~/.dory and may have DORY_* settings, so both still work.
Nothing is moved or copied: two copies of one memory would drift apart.
"""

from __future__ import annotations

import os
from pathlib import Path


def env(name: str, default: str = "") -> str:
    """Read CAPTAINCUTTLE_<name>, or DORY_<name> from before the rename. Blank counts as unset."""
    for prefix in ("CAPTAINCUTTLE_", "DORY_"):
        value = os.environ.get(prefix + name, "").strip()
        if value:
            return value
    return default


def default_db(home: Path | None = None) -> Path:
    """
    The database used when no path is given.

    ~/.captaincuttle/captaincuttle.db, unless it does not exist yet and there is a
    ~/.dory folder from before the rename. Then that one is used where it is.
    """
    home = home or Path.home()
    new, old = home / ".captaincuttle" / "captaincuttle.db", home / ".dory"
    return old / "dory.db" if old.is_dir() and not new.exists() else new


def configured_db() -> Path:
    """The database from the DB_PATH setting, or the default one."""
    path = env("DB_PATH")
    return Path(path).expanduser() if path else default_db()
