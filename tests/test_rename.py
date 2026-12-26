"""Captain Cuttle was Dory until 2.0. People who used it then must keep their memories, settings and scripts."""

import asyncio
import importlib
import sys
from pathlib import Path

import pytest

from captaincuttle import Memory, paths


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ("CAPTAINCUTTLE_DB_PATH", "DORY_DB_PATH"):
        monkeypatch.delenv(name, raising=False)


def test_new_user_gets_the_new_folder(tmp_path):
    assert paths.default_db(tmp_path) == tmp_path / ".captaincuttle" / "captaincuttle.db"


def test_old_memories_are_used_where_they_are(tmp_path):
    (tmp_path / ".dory").mkdir()
    (tmp_path / ".dory" / "dory.db").touch()
    assert paths.default_db(tmp_path) == tmp_path / ".dory" / "dory.db"


def test_an_empty_new_folder_does_not_hide_old_memories(tmp_path):
    (tmp_path / ".dory").mkdir()
    (tmp_path / ".captaincuttle").mkdir()
    assert paths.default_db(tmp_path) == tmp_path / ".dory" / "dory.db"


def test_new_database_wins_once_it_exists(tmp_path):
    (tmp_path / ".dory").mkdir()
    (tmp_path / ".captaincuttle").mkdir()
    (tmp_path / ".captaincuttle" / "captaincuttle.db").touch()
    assert paths.default_db(tmp_path) == tmp_path / ".captaincuttle" / "captaincuttle.db"


def test_old_settings_work_and_new_ones_win(monkeypatch):
    monkeypatch.setenv("DORY_MODEL", "old")
    assert paths.env("MODEL") == "old"
    monkeypatch.setenv("CAPTAINCUTTLE_MODEL", " ")
    assert paths.env("MODEL") == "old"
    monkeypatch.setenv("CAPTAINCUTTLE_MODEL", "new")
    assert paths.env("MODEL") == "new"


@pytest.mark.parametrize("name", ["CAPTAINCUTTLE_DB_PATH", "DORY_DB_PATH"])
def test_python_uses_the_same_database_as_the_command_line(tmp_path, monkeypatch, name):
    monkeypatch.setenv(name, str(tmp_path / "set.db"))
    mem = Memory()
    mem.observe("The library opens at nine")
    assert mem.graph.path == tmp_path / "set.db"
    mem.close()
    assert "nine" in Memory(db_path=tmp_path / "set.db").query("library")


def test_exports_made_before_the_rename_still_import(tmp_path):
    from captaincuttle.export.jsonld import JSONLDExporter
    from captaincuttle.graph import Graph
    from captaincuttle.schema import NodeType

    source = Graph(path=tmp_path / "a.db")
    source.add_node(NodeType.CONCEPT, "The library opens at nine")
    doc = JSONLDExporter(source).export()
    for node in doc["nodes"]:
        node["type"] = node["type"].replace("captaincuttle:", "dory:")
        node["id"] = node["id"].replace("captaincuttle.memory", "dory.memory")
    target = Graph(path=tmp_path / "b.db")
    assert JSONLDExporter.import_into(target, doc)["nodes_imported"] == 1
    assert [n.id for n in target.all_nodes()] == [n.id for n in source.all_nodes()]


@pytest.fixture
def dory(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parent.parent / "compat" / "dory-memory"))
    finders = list(sys.meta_path)
    with pytest.warns(DeprecationWarning, match="Captain Cuttle"):
        yield importlib.import_module("dory")
    sys.meta_path[:] = finders
    for name in [m for m in sys.modules if m == "dory" or m.startswith("dory.")]:
        del sys.modules[name]


def test_old_imports_give_the_same_classes(dory):
    from dory import DoryMemory
    from dory.adapters.langchain import DoryMemoryAdapter
    from dory.adapters.langgraph import DoryMemoryNode
    from dory.memory import DoryMemory as deep
    from dory.schema import NodeType
    import captaincuttle.schema
    from captaincuttle.adapters.langgraph import MemoryNode

    assert DoryMemory is deep is Memory
    assert NodeType is captaincuttle.schema.NodeType
    assert captaincuttle.schema.__spec__.name == "captaincuttle.schema"
    assert DoryMemoryNode is MemoryNode and DoryMemoryAdapter
    with pytest.raises(ImportError):
        importlib.import_module("dory.nothing_here")


def test_old_node_still_has_its_dory_property(dory, tmp_path):
    from dory.adapters.langgraph import DoryMemoryNode

    node = DoryMemoryNode(db_path=tmp_path / "n.db")
    assert node.dory is node.memory


def test_old_mcp_server_keeps_its_tool_names(dory, tmp_path, monkeypatch):
    pytest.importorskip("mcp")
    monkeypatch.setenv("DORY_DB_PATH", str(tmp_path / "m.db"))
    from captaincuttle import mcp_server
    from dory._commands import old_server

    def tools(server):
        return {t.name: t for t in asyncio.run(server.list_tools())}

    old, new = tools(old_server()), tools(mcp_server.mcp)
    assert sorted(old) == sorted(n.replace("memory_", "dory_") for n in new)
    for name, tool in new.items():
        twin = old[name.replace("memory_", "dory_")]
        schema = "inputSchema" if hasattr(tool, "inputSchema") else "input_schema"
        assert getattr(tool, schema)["properties"] == getattr(twin, schema)["properties"]
        assert "memory_get" not in twin.description and "memory_update" not in twin.description
    server = old_server()
    asyncio.run(server.call_tool("dory_observe", {"content": "Run memory_get( by hand on Mondays"}))
    said = str(asyncio.run(server.call_tool("dory_query", {"topic": "Mondays by hand"})))
    assert "Run memory_get( by hand" in said and "dory_get(<id>)" in said
