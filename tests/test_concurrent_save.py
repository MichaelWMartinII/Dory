"""Two programs with the same memory open, and saves that write only changes."""
import pytest

from captaincuttle import erasure, store
from captaincuttle.graph import Graph
from captaincuttle.pipeline.reflector import Reflector
from captaincuttle.schema import EdgeType, NodeType, ZONE_ARCHIVED


@pytest.fixture
def path(tmp_path):
    return tmp_path / "shared.db"


@pytest.fixture
def two(path):
    first = Graph(path)
    node = first.add_node(NodeType.CONCEPT, "the original text")
    first.save()
    return first, Graph(path), node.id


def test_stale_graph_does_not_undo_an_edit(two, path):
    first, stale, nid = two
    first.get_node(nid).content = "the corrected text"
    first.save()
    stale.add_node(NodeType.CONCEPT, "something else")
    stale.save()
    assert Graph(path).get_node(nid).content == "the corrected text"
    assert store.search_fts("corrected", path) == [nid]
    assert store.search_fts("original", path) == []


def test_stale_graph_does_not_revive_an_erased_memory(two, path):
    first, stale, nid = two
    erasure.forget(first, "original")
    stale.get_node(nid).activation_count += 1
    stale.add_node(NodeType.CONCEPT, "something else")
    stale.save()
    assert Graph(path).get_node(nid) is None
    assert erasure.verify(path)["erasure_holds"]


def test_stale_graph_does_not_reactivate_a_replaced_memory(two, path):
    first, stale, nid = two
    node = first.get_node(nid)
    node.zone, node.superseded_at = ZONE_ARCHIVED, "2026-01-01T00:00:00+00:00"
    first.save()
    stale.get_node(nid).zone = "expired"
    stale.save()
    assert Graph(path).get_node(nid).zone == ZONE_ARCHIVED


def test_failed_save_can_be_retried(path, monkeypatch):
    graph = Graph(path)
    node = graph.add_node(NodeType.CONCEPT, "keep me")
    real = store.save_changes
    monkeypatch.setattr(store, "save_changes", lambda *a, **k: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        graph.save()
    monkeypatch.setattr(store, "save_changes", real)
    graph.save()
    assert Graph(path).get_node(node.id) is not None


def test_edges_moved_by_a_merge_survive_a_reload(path):
    graph = Graph(path)
    a = graph.add_node(NodeType.CONCEPT, "Payments service uses Stripe for billing")
    b = graph.add_node(NodeType.CONCEPT, "Payments service uses Stripe for billing")
    c = graph.add_node(NodeType.ENTITY, "Webhook handler")
    graph.add_edge(c.id, a.id, EdgeType.USES)
    graph.add_edge(b.id, c.id, EdgeType.USES)
    graph.add_edge(a.id, b.id, EdgeType.CO_OCCURS)
    graph.save()
    assert Reflector(graph)._merge_duplicates() == 1
    graph.save()
    again = Graph(path)
    kept = next(n for n in again.all_nodes() if n.type == NodeType.CONCEPT)
    assert {(e.source_id, e.target_id) for e in again.all_edges()} == {(c.id, kept.id), (kept.id, c.id)}
    assert len(again.edges_for_node(kept.id)) == 2


def test_removed_edge_leaves_both_nodes(path):
    graph = Graph(path)
    a, b = (graph.add_node(NodeType.CONCEPT, t) for t in ("one", "two"))
    edge = graph.add_edge(a.id, b.id, EdgeType.USES)
    graph.remove_edge(edge.id)
    assert graph.edges_for_node(a.id) == graph.edges_for_node(b.id) == []
