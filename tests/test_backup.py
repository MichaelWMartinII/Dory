"""Backups: whole, private, and never in the way of another file."""
import shutil
import sqlite3
import stat
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from recordamur import store
from recordamur.backup import backup
from recordamur.graph import Graph
from recordamur.schema import NodeType

ROOT = Path(__file__).parent.parent


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "live" / "team.db"
    g = Graph(path=path)
    g.add_node(NodeType.CONCEPT, "The pool limit is 80 per pod")
    g.save()
    return path


def facts(path):
    return {n.content for n in Graph(path=path).all_nodes(zone=None)}


def cli(*args, home):
    return subprocess.run([sys.executable, str(ROOT / "recordamur_cli.py"), *map(str, args)],
                          env={"HOME": str(home), "PATH": ""}, capture_output=True, text=True)


def test_a_backup_has_saves_that_a_plain_copy_misses(db, tmp_path):
    # the connection is still open, so the save is only in the -wal file
    shutil.copyfile(db, tmp_path / "plain.db")
    with sqlite3.connect(tmp_path / "plain.db") as c:
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master")}
        assert "nodes" not in tables or c.execute("SELECT count(*) FROM nodes").fetchone()[0] == 0
    path, n = backup(db, tmp_path / "copy.db")
    assert n == 1
    assert [p.name for p in tmp_path.glob("copy*")] == ["copy.db"]   # one file, nothing beside it
    assert facts(path) == {"The pool limit is 80 per pod"}


def test_a_backup_during_writes_is_whole(db, tmp_path):
    stop, errors, started = threading.Event(), [], threading.Event()

    def write():
        i = 0
        try:
            while not stop.is_set():
                g = Graph(path=db)
                g.add_node(NodeType.CONCEPT, f"Service {i} listens on port {9000 + i}")
                g.save()
                i += 1
                started.set()
        except Exception as e:
            errors.append(e)
        finally:
            store.close_connection(db)

    t = threading.Thread(target=write)
    t.start()
    try:
        assert started.wait(10)
        copies = [backup(db, tmp_path / f"{i}.db") for i in range(10)]
    finally:
        stop.set()
        t.join()
    assert not errors
    counts = [n for _, n in copies]
    assert counts == sorted(counts)
    for path, n in copies:
        with sqlite3.connect(path) as c:
            assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert len(facts(path)) == n


def test_a_backup_never_replaces_a_file(db, tmp_path):
    taken = tmp_path / "mine.db"
    taken.write_text("important")
    with pytest.raises(ValueError, match="already exists"):
        backup(db, taken)
    with pytest.raises(ValueError, match="already exists"):
        backup(db, db)
    assert taken.read_text() == "important"
    assert facts(db) == {"The pool limit is 80 per pod"}


def test_a_failed_backup_leaves_nothing_behind(tmp_path):
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"this is not a database" * 100)
    out = tmp_path / "out"
    with pytest.raises(ValueError, match="could not be backed up"):
        backup(bad, out / "copy.db")
    assert list(out.iterdir()) == []
    with pytest.raises(ValueError, match="no memory"):
        backup(tmp_path / "typo.db")
    assert not (tmp_path / "typo.db").exists()


def test_a_team_backup_can_be_restored_with_its_keys(tmp_path):
    from recordamur.team import People
    db = tmp_path / ".recordamur" / "team.db"
    g = Graph(path=db)
    g.add_node(NodeType.CONCEPT, "Deploys need two approvals")
    g.save()
    key = People(db).add("Ana")
    r = cli("team", "backup", home=tmp_path)
    assert r.returncode == 0, r.stderr
    copy, = (tmp_path / ".recordamur" / "backups").glob("team-*.db")
    people = copy.with_suffix(".people.json")
    assert "Backed up 1 current fact to" in r.stdout and str(copy) in r.stdout
    assert {stat.S_IMODE(p.stat().st_mode) for p in (copy, people)} == {0o600}

    new = tmp_path / "new" / "team.db"
    new.parent.mkdir()
    shutil.copy(copy, new)
    shutil.copy(people, new.with_suffix(".people.json"))
    assert People(new).who(key) == "Ana"
    assert facts(new) == {"Deploys need two approvals"}


def test_your_own_memory_into_a_folder(tmp_path):
    assert cli("observe", "CONCEPT", "The gate code changed", home=tmp_path).returncode == 0
    folder = tmp_path / "usb"
    folder.mkdir()
    r = cli("backup", folder, home=tmp_path)
    assert r.returncode == 0, r.stderr
    copy, = folder.iterdir()
    assert facts(copy) == {"The gate code changed"}
    missing = cli("--graph", tmp_path / "typo.db", "backup", home=tmp_path)
    assert missing.returncode == 1 and "no memory" in missing.stderr
