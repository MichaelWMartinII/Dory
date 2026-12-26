"""
Build the made-up memory shown on the Recordamur home page.

    python examples/demo_graph.py

Every fact goes through the real write path, so the corrections and most of the
links are Recordamur's own work. Only the dates and names are set by hand, to
spread the facts over a team and six months. Writes docs/demo.html (the full graph view) and
docs/graph-view.js with docs/demo-data.js, which the home page uses.
"""

import json
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from recordamur import session, visualize
from recordamur.graph import Graph
from recordamur.schema import EdgeType, NodeType, ZONE_ACTIVE, ZONE_ARCHIVED

# (month-day, who saved it, kind, fact)
FACTS = [
    ("01-05", "Ana", "ENTITY", "checkout-api, the service that takes payments"),
    ("01-05", "Ana", "ENTITY", "Ana, tech lead"),
    ("01-06", "Ana", "ENTITY", "Ben, who owns the database"),
    ("01-06", "Ana", "ENTITY", "Priya, who runs releases"),
    ("01-07", "Ana", "ENTITY", "Theo, who works on search"),
    ("01-08", "Ben", "CONCEPT", "staging-db runs Postgres 15 on port 5432"),
    ("01-08", "Priya", "PROCEDURE", "To deploy checkout-api: merge, wait for the canary, then promote"),
    ("01-09", "Priya", "CONCEPT", "Deploys to production need two approvals"),
    ("01-13", "Ana", "CONCEPT", "The refund endpoint must be idempotent"),
    ("01-15", "Theo", "ENTITY", "search-indexer, the service that builds the search index"),
    ("01-16", "Theo", "CONCEPT", "search-indexer reads from the read replica, never the primary"),
    ("01-20", "Ben", "CONCEPT", "The connection pool limit is 50 per pod"),
    ("01-22", "Priya", "EVENT", "The v3 launch is on March 10"),
    ("01-27", "Ana", "CONCEPT", "checkout-api keeps idempotency keys for 24 hours"),
    ("02-03", "Ben", "EVENT", "The orders table was split by month"),
    ("02-05", "Theo", "CONCEPT", "The index rebuild takes 40 minutes"),
    ("02-10", "Priya", "CONCEPT", "The canary gets 5% of traffic"),
    ("02-12", "Ana", "BELIEF", "Retries caused most of last year's double charges"),
    ("02-17", "Theo", "CONCEPT", "Search results are cached in Redis for ten minutes"),
    ("02-19", "Ben", "PROCEDURE", "When the replica lags: pause search-indexer, then check for long queries"),
    ("02-24", "Priya", "EVENT", "The v3 launch is on March 24"),
    ("03-02", "Ben", "CONCEPT", "staging-db runs Postgres 16 on port 5432"),
    ("03-05", "Ana", "CONCEPT", "Payment webhooks can arrive twice and out of order"),
    ("03-09", "Priya", "CONCEPT", "Flags live in the config repo, not in the dashboard"),
    ("03-12", "Theo", "CONCEPT", "Tests that touch Redis are flaky on the shared runners"),
    ("03-18", "Ben", "CONCEPT", "The connection pool limit is 80 per pod"),
    ("03-24", "Priya", "EVENT", "v3 shipped with one rollback"),
    ("03-26", "Ana", "CONCEPT", "The rollback came from a missing index on refunds"),
    ("03-30", "Theo", "CONCEPT", "The index rebuild takes 12 minutes"),
    ("04-06", "Priya", "CONCEPT", "The canary gets 10% of traffic"),
    ("04-08", "Ana", "PREFERENCE", "Ana wants migrations in their own pull request"),
    ("04-14", "Ben", "PROCEDURE", "To add an index on a big table: create it concurrently, off peak"),
    ("04-20", "Theo", "CONCEPT", "Search falls back to Postgres when Redis is down"),
    ("04-27", "Priya", "CONCEPT", "The on-call handoff is Monday at 10"),
    ("05-04", "Ben", "CONCEPT", "Nightly backups are restored to staging every Sunday"),
    ("05-11", "Ana", "CONCEPT", "checkout-api keeps idempotency keys for 72 hours"),
    ("05-18", "Theo", "BELIEF", "Most slow searches come from one-letter prefixes"),
    ("05-26", "Priya", "PREFERENCE", "Priya wants release notes written before the merge"),
    ("06-01", "Ben", "CONCEPT", "Old order partitions move to cold storage after a year"),
    ("06-08", "Ana", "CONCEPT", "The payment provider rate limit is 100 requests per second"),
]

# Links an assistant would add on top of the automatic ones: (from, to, type), by opening words.
LINKS = [
    ("Ana, tech", "checkout-api, the", "WORKS_ON"),
    ("Ben, who", "staging-db runs Postgres 16", "WORKS_ON"),
    ("Priya, who", "To deploy", "WORKS_ON"),
    ("Theo, who", "search-indexer, the", "WORKS_ON"),
    ("Ana, tech", "Ana wants", "PREFERS"),
    ("Priya, who", "Priya wants", "PREFERS"),
    ("Retries caused", "The refund endpoint", "CAUSED"),
    ("The refund endpoint", "checkout-api keeps idempotency keys for 72", "RELATED_TO"),
    ("Payment webhooks", "checkout-api keeps idempotency keys for 72", "CAUSED"),
    ("The rollback came", "To add an index", "RELATED_TO"),
    ("v3 shipped", "The rollback came", "RELATED_TO"),
    ("When the replica", "search-indexer reads", "RELATED_TO"),
    ("Search falls back", "Search results", "RELATED_TO"),
    ("To deploy", "Deploys to production", "RELATED_TO"),
    ("To deploy", "The canary gets 10%", "RELATED_TO"),
    ("The orders table", "Old order", "RELATED_TO"),
]

QUESTIONS = [
    "How long do we keep idempotency keys?",
    "What caused the rollback?",
    "What if the replica lags?",
    "What is the pool limit?",
]


def build(path: Path) -> Graph:
    graph = Graph(path)
    ids: dict[str, str] = {}
    for day, who, kind, text in FACTS:
        report: dict = {}
        [ids[text]] = session.observe_many(text, NodeType(kind), graph, report=report)
        node, when = graph.get_node(ids[text]), f"2026-{day}T12:00:00+00:00"
        node.created_at = node.last_activated = when
        node.metadata["by"] = who
        for old in report.get("replaced", {}).values():
            graph.get_node(old).superseded_at = when
        graph.save()

    def find(start: str) -> str:
        [hit] = [i for text, i in ids.items() if text.startswith(start)]
        return hit

    for a, b, kind in LINKS:
        graph.add_edge(find(a), find(b), EdgeType(kind), weight=0.8)
    graph.save()
    return graph


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        graph = build(Path(tmp) / "demo.db")
        zones, docs = [ZONE_ACTIVE, ZONE_ARCHIVED], ROOT / "docs"
        visualize.open_visualization(graph, docs / "demo.html", zones, open_browser=False, demo_queries=QUESTIONS)
        data = visualize.graph_data(graph, zones)
    (docs / "demo-data.js").write_text(
        f"const DEMO = {json.dumps(data, ensure_ascii=False)};\nconst DEMO_QUESTIONS = {json.dumps(QUESTIONS)};\n", encoding="utf-8")
    shutil.copy(ROOT / "recordamur" / "graph_view.js", docs / "graph-view.js")
    print(f"{len(data['nodes'])} facts, {len(data['links'])} links written to {docs}")


if __name__ == "__main__":
    main()
