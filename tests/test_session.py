"""Tests for session.py — high-level session API."""
import pytest
from recordamur import session, store
from recordamur.schema import NodeType, EdgeType


def test_observe_adds_node(graph):
    node_id = session.observe("Michael uses Python", NodeType.PREFERENCE, graph)
    assert graph.get_node(node_id) is not None
    assert graph.get_node(node_id).content == "Michael uses Python"


def test_observe_returns_node_id(graph):
    node_id = session.observe("some fact", NodeType.CONCEPT, graph)
    assert isinstance(node_id, str)
    assert len(node_id) > 0


def test_observe_with_tags(graph):
    node_id = session.observe("tagged fact", NodeType.ENTITY, graph, tags=["a", "b"])
    assert graph.get_node(node_id).tags == ["a", "b"]


def test_link_creates_edge(graph):
    n1 = graph.add_node(NodeType.ENTITY, "Dory")
    n2 = graph.add_node(NodeType.CONCEPT, "memory graph")
    session.link(n1.id, n2.id, EdgeType.USES, graph)

    edges = graph.edges_for_node(n1.id)
    assert len(edges) == 1
    assert edges[0].type == EdgeType.USES


def test_write_turn_logs_to_observations(db_path):
    from recordamur.graph import Graph
    g = Graph(path=db_path)
    obs_id = session.write_turn("hello world", g, role="user", session_id="s1")

    rows = store.get_observations(db_path, session_id="s1")
    assert len(rows) == 1
    assert rows[0]["content"] == "hello world"
    assert rows[0]["role"] == "user"
    assert rows[0]["id"] == obs_id


def test_write_turn_returns_obs_id(graph):
    obs_id = session.write_turn("some turn", graph)
    assert isinstance(obs_id, str)


def test_query_returns_string(populated_graph):
    graph, n1, *_ = populated_graph
    result = session.query("AllergyFind", graph)
    assert isinstance(result, str)


def test_query_includes_relevant_content(populated_graph):
    graph, n1, *_ = populated_graph
    result = session.query("AllergyFind", graph)
    assert "AllergyFind" in result


def test_query_no_match_returns_placeholder(graph):
    result = session.query("xyzqwerty", graph)
    assert "no" in result.lower()


def test_end_session_returns_stats(graph):
    result = session.end_session(graph)
    assert "pruned_edges" in result
    assert "promoted_core" in result
    assert "demoted_core" in result


# --- auto-linking ---

def _linked(graph, a, b):
    return any({e.source_id, e.target_id} == {a, b} for e in graph.edges_for_node(a))


def test_new_fact_links_to_the_projects_it_names(graph):
    shop = graph.add_node(NodeType.ENTITY, "AllergyFind")
    db = graph.add_node(NodeType.CONCEPT, "SQLite")
    other = graph.add_node(NodeType.ENTITY, "FerroBot")
    nid = session.observe("AllergyFind keeps its menu data in SQLite on the dev box", NodeType.CONCEPT, graph)
    assert _linked(graph, nid, shop.id) and _linked(graph, nid, db.id)
    assert not _linked(graph, nid, other.id)


def test_project_heading_counts_as_its_name(graph):
    proj = graph.add_node(NodeType.ENTITY, "Project: Pellucid — personal finance tracker in ~/Repo/Pellucid")
    nid = session.observe("Pellucid now syncs every thirty minutes", NodeType.EVENT, graph)
    assert _linked(graph, nid, proj.id)


def test_capitalised_name_is_not_found_in_a_plain_word(graph):
    proj = graph.add_node(NodeType.ENTITY, "Agent")
    nid = session.observe("Research on long-term agent memory systems", NodeType.CONCEPT, graph)
    assert not _linked(graph, nid, proj.id)


def test_one_shared_word_is_not_a_link(graph):
    a = graph.add_node(NodeType.CONCEPT, "The prompt template for the weekly report was rewritten")
    graph.save()
    nid = session.observe("Ternary models need a different chat prompt", NodeType.CONCEPT, graph)
    assert not _linked(graph, nid, a.id)


def test_two_shared_words_are_a_link_when_nothing_is_named(graph):
    a = graph.add_node(NodeType.CONCEPT, "Ternary quantization keeps bonsai models small")
    graph.save()
    nid = session.observe("Bonsai ternary weights run slowly on the laptop", NodeType.CONCEPT, graph)
    assert _linked(graph, nid, a.id)


def test_words_in_file_paths_are_not_a_link(graph):
    a = graph.add_node(NodeType.CONCEPT, "Benchmark resume command lives in /Users/sam/Repo/bench")
    graph.save()
    nid = session.observe("Secret project source is under /Users/sam/Repo/secret", NodeType.CONCEPT, graph)
    assert not _linked(graph, nid, a.id)
