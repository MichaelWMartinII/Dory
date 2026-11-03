"""Tests for dory/mcp_server.py — MCP tool functions called directly."""
import pytest

mcp = pytest.importorskip("mcp", reason="mcp package not installed")


@pytest.fixture
def mcp_db(tmp_path, monkeypatch):
    """Redirect MCP tools to a fresh temp DB."""
    db_path = tmp_path / "mcp_test.db"
    monkeypatch.setenv("DORY_DB_PATH", str(db_path))
    return db_path


def test_dory_stats_returns_string(mcp_db):
    from dory.mcp_server import dory_stats

    result = dory_stats()
    assert isinstance(result, str)
    assert "Nodes:" in result
    assert "Edges:" in result


def test_dory_observe_stores_node(mcp_db):
    from dory.mcp_server import dory_observe, dory_stats

    result = dory_observe("Sam prefers local-first AI", "PREFERENCE")
    assert "Stored" in result
    assert "PREFERENCE" in result

    stats = dory_stats()
    assert "Nodes: 1" in stats


def test_dory_observe_concept_default_type(mcp_db):
    from dory.mcp_server import dory_observe

    result = dory_observe("spreading activation is a memory retrieval technique")
    assert "Stored" in result
    assert "CONCEPT" in result


def test_dory_observe_invalid_type_returns_error(mcp_db):
    from dory.mcp_server import dory_observe

    result = dory_observe("some content", "NOT_A_TYPE")
    assert "Invalid" in result


def test_dory_query_returns_string(mcp_db):
    from dory.mcp_server import dory_observe, dory_query

    dory_observe("Sam uses Python for all projects", "CONCEPT")
    result = dory_query("Python development")
    assert isinstance(result, str)


def test_dory_query_empty_graph(mcp_db):
    from dory.mcp_server import dory_query

    result = dory_query("anything")
    assert isinstance(result, str)


def test_dory_consolidate_returns_summary(mcp_db):
    from dory.mcp_server import dory_consolidate

    result = dory_consolidate()
    assert "Consolidation complete" in result
    assert "Pruned edges" in result
    assert "Duplicates merged" in result


def test_dory_stats_reflects_observed_nodes(mcp_db):
    from dory.mcp_server import dory_observe, dory_stats

    dory_observe("AllergyFind is a B2B allergen platform", "ENTITY")
    dory_observe("FastAPI is the web framework used", "CONCEPT")

    stats = dory_stats()
    assert "Nodes: 2" in stats


def test_dory_observe_multiple_nodes_accumulate(mcp_db):
    from dory.mcp_server import dory_observe, dory_stats

    for i in range(5):
        dory_observe(f"distinct memory item number {i}", "CONCEPT")

    stats = dory_stats()
    assert "Nodes: 5" in stats


def test_dory_query_get_update_roundtrip(mcp_db):
    from dory.mcp_server import dory_observe, dory_query, dory_get, dory_update
    import re

    dory_observe("Sam's dog is named Biscuit and she is a mixed breed", "ENTITY")
    out = dory_query("dog name")
    nid = re.search(r"#([0-9a-f]{8})", out).group(1)
    assert "Biscuit" in dory_get(nid)
    res = dory_update(nid, "Sam's dog is named Biscuit and she is a beagle mix")
    assert res.startswith("Updated:")
    new_id = res.split("#")[-1]
    assert "archived" in dory_get(nid)
    assert f"#{new_id}" in dory_query("dog name")


def test_dory_update_bad_input(mcp_db):
    from dory.mcp_server import dory_observe, dory_update
    import re

    assert dory_update("nope", "x") == "Not updated: no memory with id nope"
    nid = re.search(r"#([0-9a-f]{8})", dory_observe("A fact to correct later")).group(1)
    assert dory_update(nid, "  ").startswith("Not updated:")


def test_dory_query_budget(mcp_db):
    from dory.mcp_server import dory_observe, dory_query

    for i in range(60):
        dory_observe(f"Fact {i} about the budget card number {i}")
    assert len(dory_query("budget card", budget_tokens=200)) <= 200 * 4


def test_dory_observe_reports_correction(mcp_db):
    from dory.mcp_server import dory_observe

    base = ("Revolving card debt on the payoff plan was {} on 2026-10-22, ordered Northwind then "
            "Bluebird then Juniper at about 900 dollars per month until it is cleared")
    dory_observe(base.format("$18,420"))
    assert "Corrected" in dory_observe(base.format("$19,055"))
