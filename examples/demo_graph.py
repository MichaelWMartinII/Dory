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
    ("01-06", "Ana", "ENTITY", "Switchback, the trail map app"),
    ("01-06", "Ana", "ENTITY", "Ana, who leads the team"),
    ("01-08", "Ana", "ENTITY", "Ben, who draws the maps"),
    ("01-12", "Ana", "ENTITY", "Priya, the backend engineer"),
    ("01-13", "Ana", "CONCEPT", "The Monday meeting is at 9:30"),
    ("01-15", "Priya", "CONCEPT", "Switchback keeps its data in Postgres"),
    ("01-20", "Ana", "EVENT", "The launch is on June 12"),
    ("01-20", "Ana", "CONCEPT", "Ana is running the launch"),
    ("01-22", "Priya", "CONCEPT", "The backup time is 2 am"),
    ("02-02", "Ana", "PREFERENCE", "Ana prefers email to calls"),
    ("02-03", "Ben", "BELIEF", "Hikers lose signal right where they need a map"),
    ("02-05", "Priya", "CONCEPT", "The wifi password changes monthly"),
    ("02-10", "Ana", "CONCEPT", "The Switchback price is $6 a month"),
    ("02-12", "Ben", "PREFERENCE", "Ben works best in the mornings"),
    ("02-17", "Priya", "CONCEPT", "Trail maps are saved to the phone for offline use"),
    ("02-24", "Ben", "CONCEPT", "The team eats lunch at noon"),
    ("03-02", "Ana", "ENTITY", "Theo, who answers support email"),
    ("03-05", "Priya", "PROCEDURE", "To ship: run the tests, tag the build, email Ana"),
    ("03-09", "Theo", "EVENT", "The beta opened to 40 hikers"),
    ("03-16", "Ben", "CONCEPT", "Contour lines are drawn every 40 feet"),
    ("03-24", "Theo", "CONCEPT", "Beta hikers want elevation on every trail"),
    ("03-30", "Priya", "CONCEPT", "The backup time is 3 am"),
    ("04-07", "Ana", "CONCEPT", "The Monday meeting is at 10:15"),
    ("04-14", "Theo", "CONCEPT", "The Switchback price is $4 a month"),
    ("04-20", "Ben", "CONCEPT", "Cedar Falls is flat and four miles long"),
    ("04-22", "Ben", "EVENT", "Ben mapped Cedar Falls"),
    ("04-28", "Ana", "BELIEF", "A quiet launch beats a late one"),
    ("05-02", "Theo", "CONCEPT", "Refunds go through the app stores"),
    ("05-03", "Ana", "CONCEPT", "The budget for launch ads is $1,500"),
    ("05-06", "Ben", "EVENT", "Ben finished the elevation maps"),
    ("05-09", "Theo", "PROCEDURE", "Lost map: ask for the phone model, then resend the download"),
    ("05-12", "Priya", "CONCEPT", "App store review takes about three days"),
    ("05-12", "Priya", "EVENT", "The app store deadline is June 8"),
    ("05-20", "Ana", "CONCEPT", "Rosa from Outdoors Weekly gets an early copy"),
    ("05-21", "Theo", "PREFERENCE", "Rosa likes short emails with pictures"),
    ("05-28", "Ben", "EVENT", "The launch is on June 26"),
    ("05-29", "Priya", "EVENT", "The app store deadline is June 22"),
    ("06-01", "Theo", "CONCEPT", "Beginners ask for an easy first hike"),
    ("06-02", "Priya", "CONCEPT", "Old phones run out of space after nine maps"),
    ("06-04", "Priya", "CONCEPT", "Priya is on call the week of the launch"),
    ("06-05", "Theo", "CONCEPT", "Support closes at 5 on Fridays"),
    ("06-08", "Ana", "EVENT", "The launch party is at the Cedar Falls picnic tables"),
]

# Links an assistant would add on top of the automatic ones: (from, to, type), by opening words.
LINKS = [
    ("Ana, who", "Switchback, the", "WORKS_ON"),
    ("Ben, who", "Switchback, the", "WORKS_ON"),
    ("Priya, the", "Switchback, the", "WORKS_ON"),
    ("Theo, who", "Switchback, the", "WORKS_ON"),
    ("Ana, who", "Ana prefers", "PREFERS"),
    ("Ben, who", "Ben works", "PREFERS"),
    ("Theo, who", "Support closes", "RELATED_TO"),
    ("Theo, who", "Refunds go", "RELATED_TO"),
    ("Theo, who", "Lost map", "RELATED_TO"),
    ("Switchback, the", "The launch is on June 26", "RELATED_TO"),
    ("Hikers lose", "Trail maps are", "CAUSED"),
    ("Beta hikers", "Ben finished", "CAUSED"),
    ("Beginners ask", "Cedar Falls is", "RELATED_TO"),
    ("Old phones", "Lost map", "RELATED_TO"),
    ("App store review", "The app store deadline is June 22", "RELATED_TO"),
    ("The app store deadline is June 22", "The launch is on June 26", "RELATED_TO"),
    ("Rosa likes", "Rosa from", "RELATED_TO"),
]

QUESTIONS = [
    "When is the launch?",
    "Where should beginners start?",
    "How do I email Rosa?",
    "What's the price now?",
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
