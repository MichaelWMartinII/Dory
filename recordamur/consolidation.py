from __future__ import annotations

from datetime import datetime, timezone

from .graph import Graph
from .schema import now_iso, ZONE_ACTIVE, STRUCTURAL_EDGE_TYPES


def _percentile_salience(graph: Graph, pct: float) -> float | None:
    """Return the Nth-percentile salience across active nodes, or None if too few nodes."""
    saliences = sorted(n.salience for n in graph.all_nodes() if n.zone == ZONE_ACTIVE)
    if len(saliences) < 10:
        return None
    idx = max(0, int(len(saliences) * pct / 100) - 1)
    return saliences[idx]


def _days_since(iso_timestamp: str) -> float:
    try:
        last = datetime.fromisoformat(iso_timestamp)
        return (datetime.now(timezone.utc) - last).total_seconds() / 86400
    except Exception:
        return 0.0


def strengthen(traversed_edge_ids: list[str], graph: Graph, delta: float = 0.05) -> None:
    """Reinforce edges that were traversed during a session."""
    now = now_iso()
    for edge in graph.all_edges():
        if edge.id in traversed_edge_ids:
            edge.weight = min(1.0, edge.weight + delta)
            edge.activation_count += 1
            edge.last_activated = now


def _both_active(graph: Graph, edge) -> bool:
    a, b = graph.get_node(edge.source_id), graph.get_node(edge.target_id)
    return a is not None and b is not None and a.zone == ZONE_ACTIVE and b.zone == ZONE_ACTIVE


LINK_FLOOR = 0.05


def decay(graph: Graph) -> None:
    """
    Decay all edge weights proportional to time since last activation.

    A link between two current facts weakens to LINK_FLOOR and stays there.
    It used to fall to nothing about three weeks after its last use and be
    pruned, while the facts themselves lasted for months, so most older facts
    ended up linked to nothing.
    """
    now = now_iso()
    for edge in graph.all_edges():
        if edge.type in STRUCTURAL_EDGE_TYPES:
            continue
        days = _days_since(edge.last_activated)
        weight = max(0.0, edge.weight - edge.decay_rate * days)
        if _both_active(graph, edge):
            weight = max(weight, min(edge.weight, LINK_FLOOR))
        edge.weight = weight
        edge.last_activated = now  # reset so next decay only subtracts the delta since now


def prune(graph: Graph, min_weight: float = 0.05) -> int:
    """
    Remove weak edges that touch a fact no longer current.

    A link between two current facts is kept however weak it is: decay leaves
    it at LINK_FLOOR, where it barely spreads activation but still says the two
    are related.
    """
    to_remove = [
        eid for eid, e in graph._edges.items()
        if e.weight < min_weight and e.type not in STRUCTURAL_EDGE_TYPES and not _both_active(graph, e)
    ]
    for eid in to_remove:
        graph.remove_edge(eid)
    return len(to_remove)


CORE_MIN, CORE_MAX, CORE_SHARE = 5, 25, 0.05


def core_capacity(graph: Graph) -> int:
    """How many core memories a graph of this size gets.

    A percentile rule alone always promotes the top 20%, so the "always known"
    set grew with the graph (90 of 195 nodes on a real graph) and stopped
    meaning anything. Core is now a small fixed-size set.
    """
    active = sum(1 for n in graph.all_nodes() if n.zone == ZONE_ACTIVE)
    return max(CORE_MIN, min(CORE_MAX, round(active * CORE_SHARE)))


def _top_ids(graph: Graph, k: int) -> set[str]:
    ranked = sorted(
        (n for n in graph.all_nodes() if n.zone == ZONE_ACTIVE),
        key=lambda n: -n.salience,
    )
    return {n.id for n in ranked[:k]}


def promote_core(graph: Graph, threshold: float = 0.65) -> list[str]:
    """Flag high-salience nodes as core memories.

    A node must clear the salience bar (the 80th percentile on graphs with
    enough nodes, else ``threshold``) and rank inside the core capacity.
    """
    effective = _percentile_salience(graph, 80) or threshold
    top = _top_ids(graph, core_capacity(graph))
    promoted = []
    for node in graph.all_nodes():
        if not node.is_core and node.salience >= effective and node.id in top:
            node.is_core = True
            promoted.append(node.id)
    return promoted


def demote_core(graph: Graph, threshold: float = 0.25) -> list[str]:
    """Remove core flag from nodes whose salience has fallen.

    A core node is demoted when its salience drops below the 25th percentile
    (or ``threshold`` on small graphs), when it falls outside twice the core
    capacity, or when it is no longer active.
    """
    effective = _percentile_salience(graph, 25) or threshold
    keep = _top_ids(graph, 2 * core_capacity(graph))
    demoted = []
    for node in graph.all_nodes(zone=None):
        if node.is_core and (
            node.salience < effective or node.id not in keep or node.zone != ZONE_ACTIVE
        ):
            node.is_core = False
            demoted.append(node.id)
    return demoted


def run(graph: Graph, summarizer=None) -> dict:
    """Full consolidation pass: decay → prune → promote/demote → zone management → dedup → session summary."""
    from .pipeline.decayer import Decayer
    from .pipeline.reflector import Reflector
    from . import store

    decay(graph)
    pruned = prune(graph)
    promoted = promote_core(graph)
    demoted = demote_core(graph)
    graph._recompute_salience()

    decayer_stats = Decayer(graph).run()
    reflector_stats = Reflector(graph).run()

    summary_node_id = None
    if summarizer is not None:
        obs = store.get_observations(graph.path, session_id=summarizer.session_id, limit=500)
        if obs:
            # Most recent first from DB → reverse for chronological order
            turns = [{"role": o.get("role", "user"), "content": o["content"]} for o in reversed(obs)]
            session_date = obs[0].get("created_at", "")[:10] or None
            summary_node_id = summarizer.summarize_session(turns, session_date=session_date)

    return {
        "pruned_edges": pruned,
        "promoted_core": len(promoted),
        "demoted_core": len(demoted),
        "archived_nodes": decayer_stats["archived"],
        "expired_nodes": decayer_stats["expired"],
        "restored_nodes": decayer_stats["restored"],
        "duplicates_merged": reflector_stats["duplicates_merged"],
        "supersessions": reflector_stats["supersessions_applied"],
        "session_summary": summary_node_id,
    }
