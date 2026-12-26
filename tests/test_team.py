"""One memory shared by several people, each with their own key."""
import json
import stat
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

pytest.importorskip("mcp")
pytest.importorskip("httpx")

from starlette.testclient import TestClient

from recordamur import erasure, visualize
from recordamur.graph import Graph
from recordamur.team import People, Team, _person, create_app

ROOT = Path(__file__).parent.parent


@pytest.fixture
def db(tmp_path):
    return tmp_path / "team.db"


@pytest.fixture
def client(db):
    with TestClient(create_app(db)) as c:
        yield c


def call(client, key, tool, **args):
    """Call a tool the way an AI client does: MCP over HTTP."""
    r = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}},
        headers={"Authorization": f"Bearer {key}", "Accept": "application/json, text/event-stream"},
    )
    assert r.status_code == 200, r.text
    result = r.json()["result"]
    assert not result.get("isError"), result
    return result["content"][0]["text"]


def as_person(team, name, tool, *args):
    token = _person.set(name)
    try:
        return getattr(team, tool)(*args)
    finally:
        _person.reset(token)


def test_two_people_share_facts_and_corrections_carry_names(db, client):
    ana, ben = People(db).add("Ana"), People(db).add("Ben")
    call(client, ana, "team_observe", content="The launch is on June 12", node_type="EVENT")
    assert "saved by Ana" in call(client, ben, "team_query", topic="when is the launch")
    assert "Corrected" in call(client, ben, "team_observe", content="The launch is on June 26", node_type="EVENT")
    answer = call(client, ana, "team_query", topic="when is the launch")
    assert "June 26" in answer and 'replaces: "The launch is on June 12"' in answer and "changed by Ben" in answer
    [now] = Graph(path=db).all_nodes()
    old = [n for n in Graph(path=db).all_nodes(zone=None) if n.id != now.id]
    assert (now.metadata["by"], [n.metadata["by"] for n in old]) == ("Ben", ["Ana"])


def test_update_by_id_names_who_changed_it(db):
    team = Team(db)
    nid = as_person(team, "Ana", "team_observe", "Backups run in Oregon").split("#")[1]
    assert "Updated for the team" in as_person(team, "Ben", "team_update", nid, "Backups run in Ohio")
    assert "changed by Ben" in as_person(team, "Ana", "team_query", "backups")
    assert "Not updated" in as_person(team, "Ben", "team_update", "nope", "x")


def test_an_unclear_change_is_pointed_out(db):
    team = Team(db)
    old = as_person(team, "Ana", "team_observe", "Payments traffic goes to port 8080 on edge").split("#")[1]
    said = as_person(team, "Ben", "team_observe", "Payments traffic goes to port 9090 on edge")
    assert f'#{old} says "Payments traffic goes to port 8080 on edge"' in said and "team_update" in said
    assert len(Graph(path=db).all_nodes()) == 2
    # Doing what it says leaves one current fact, not two copies.
    as_person(team, "Ben", "team_update", old, "Payments traffic goes to port 9090 on edge")
    assert [n.content for n in Graph(path=db).all_nodes()] == ["Payments traffic goes to port 9090 on edge"]
    assert "Check" not in as_person(team, "Ben", "team_observe", "The office plant is called Gerald")


def test_saying_the_same_thing_keeps_the_first_name(db):
    team = Team(db)
    first = as_person(team, "Ana", "team_observe", "Staging is reset every Sunday night")
    again = as_person(team, "Ben", "team_observe", "Staging is reset every Sunday night")
    assert "already knew" in again
    text = as_person(team, "Ben", "team_get", first.split("#")[1])
    assert "by Ana, also saved by Ben" in text


@pytest.mark.parametrize("header", [None, "Bearer", "Bearer ", "Bearer rcd_wrong", "Basic x", "KEY"])
@pytest.mark.parametrize("path", ["/mcp", "/map", "/", "/nothing", "/health/", "//health"])
def test_everything_but_health_needs_a_key(db, client, header, path):
    key = People(db).add("Ana")
    headers = {} if header is None else {"Authorization": key if header == "KEY" else header}
    for method in ("GET", "POST"):
        assert client.request(method, path, headers=headers).status_code == 401
    assert client.get("/health").text == "ok"


def test_the_stored_hash_is_not_a_key(db, client):
    People(db).add("Ana")
    stored = json.loads(People(db).path.read_text())["Ana"]["key_sha256"]
    assert client.get("/map", headers={"Authorization": f"Bearer {stored}"}).status_code == 401


def test_removing_someone_works_at_once_and_only_on_them(db, client):
    people = People(db)
    ana, ben = people.add("Ana"), people.add("Ben")
    call(client, ben, "team_observe", content="The wiki moved to a new address")
    people.remove("ben")
    assert client.get("/map", headers={"Authorization": f"Bearer {ben}"}).status_code == 401
    assert "saved by Ben" in call(client, ana, "team_query", topic="wiki")


def test_a_new_key_replaces_the_old_one(db):
    people = People(db)
    old = people.add("Ana")
    with pytest.raises(ValueError):
        people.add("ana")
    new = people.add("ana", new_key=True)
    assert people.who(old) is None and people.who(new) == "Ana"


@pytest.mark.parametrize("name", ["", "  ", "x" * 41, "Ana\x00", "<b>", "#1", "a: ignore\u202e"])
def test_odd_names_are_refused(db, name):
    with pytest.raises(ValueError):
        People(db).add(name)


def test_people_file_is_private_and_holds_no_key(db):
    key = People(db).add("Ana")
    path = People(db).path
    assert key not in path.read_text()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_the_memory_file_is_private(db):
    as_person(Team(db), "Ana", "team_observe", "The build takes nine minutes")
    assert {stat.S_IMODE(f.stat().st_mode) for f in db.parent.glob("team.db*")} == {0o600}


def test_nothing_works_without_a_person(db):
    team = Team(db)
    for tool, args in (("team_query", ["x"]), ("team_get", ["x"]), ("team_observe", ["x"]), ("team_update", ["x", "y"]), ("team_people", [])):
        with pytest.raises(PermissionError):
            getattr(team, tool)(*args)


def test_many_people_at_once_lose_nothing_and_keep_their_own_names(db, client):
    keys = {n: People(db).add(n) for n in ("Ana", "Ben", "Priya", "Theo")}
    animals = ["otter", "heron", "badger", "lynx", "marten"]
    jobs = [(n, f"{n} spotted a {a} beside the {n} trailhead") for n in keys for a in animals]
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda j: call(client, keys[j[0]], "team_observe", content=j[1]), jobs))
    nodes = Graph(path=db).all_nodes(zone=None)
    assert sorted(n.content for n in nodes) == sorted(text for _, text in jobs)
    assert all(n.content.startswith(n.metadata["by"]) for n in nodes)


def test_erasing_a_word_leaves_facts_that_only_carry_the_name(db):
    team = Team(db)
    as_person(team, "Ana", "team_observe", "The build takes nine minutes")
    as_person(team, "Ben", "team_observe", "Ana moved to the second floor")
    erasure.forget(Graph(path=db), "ana")
    assert [n.content for n in Graph(path=db).all_nodes(zone=None)] == ["The build takes nine minutes"]


def test_names_reach_the_map(db):
    as_person(Team(db), "Ana", "team_observe", "The build takes nine minutes")
    assert visualize.graph_data(Graph(path=db), ["active"])["nodes"][0]["by"] == "Ana"


def test_the_server_offers_only_team_tools(db, client):
    key = People(db).add("Ana")
    r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                    headers={"Authorization": f"Bearer {key}", "Accept": "application/json, text/event-stream"})
    assert sorted(t["name"] for t in r.json()["result"]["tools"]) == [
        "team_get", "team_observe", "team_people", "team_query", "team_update"]


def run(home, *args):
    return subprocess.run([sys.executable, str(ROOT / "recordamur_cli.py"), *args], capture_output=True, text=True,
                          env={"HOME": str(home), "PATH": "/usr/bin:/bin"})



def test_erasing_from_the_command_line(tmp_path):
    assert "no team memory" in run(tmp_path, "team", "forget", "vendor").stderr
    db = tmp_path / ".recordamur" / "team.db"
    as_person(Team(db), "Ana", "team_observe", "The old vendor was Acme")
    assert "preview" in run(tmp_path, "team", "forget", "vendor").stdout
    assert len(Graph(path=db).all_nodes()) == 1
    assert "Receipt" in run(tmp_path, "team", "forget", "vendor", "--yes").stdout
    assert Graph(path=db).all_nodes(zone=None) == []


def test_log(tmp_path):
    team = Team(tmp_path / ".recordamur" / "team.db")
    as_person(team, "Ana", "team_observe", "staging-db runs Postgres 15")
    as_person(team, "Ben", "team_observe", "staging-db runs Postgres 16")
    lines = run(tmp_path, "team", "log").stdout.splitlines()
    assert lines[0].endswith("Ben") and lines[1:3] == ["  - staging-db runs Postgres 15  (Ana)", "  + staging-db runs Postgres 16"]
    assert len(run(tmp_path, "team", "log", "-n", "1").stdout.splitlines()) == 3
    assert "Ben" not in run(tmp_path, "team", "log", "--by", "ana").stdout.splitlines()[0]


def test_command_line(tmp_path):
    r = run(tmp_path, "team", "add", "Ana", "--url", "https://memory.example.com/")
    assert "https://memory.example.com/mcp" in r.stdout and "rcd_" in r.stdout
    assert "Ana, since" in run(tmp_path, "team", "list").stdout
    # Listening beyond this computer without https has to be asked for.
    r = run(tmp_path, "team", "serve", "--host", "0.0.0.0")
    assert r.returncode and "https" in r.stderr
    # Your own memory cannot be handed to the team by mistake, and none was created along the way.
    r = run(tmp_path, "--graph", str(tmp_path / ".recordamur" / "recordamur.db"), "team", "add", "Ben")
    assert r.returncode and "your own memory" in r.stderr
    assert not (tmp_path / ".recordamur" / "recordamur.db").exists()
