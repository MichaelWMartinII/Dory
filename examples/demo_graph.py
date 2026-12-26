"""
Build the made-up memory shown on the Captain Cuttle home page.

    python examples/demo_graph.py

Every fact goes through the real write path, so the corrections and most of the
links are Captain Cuttle's own work. Only the dates are set by hand, to spread the
facts over six months. Writes docs/demo.html (the full graph view) and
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

from captaincuttle import session, visualize
from captaincuttle.graph import Graph
from captaincuttle.schema import EdgeType, NodeType, ZONE_ACTIVE, ZONE_ARCHIVED

# (month-day, kind, fact)
FACTS = [
    ("01-06", "ENTITY", "Switchback, the trail map app"),
    ("01-06", "ENTITY", "Ana, who leads the team"),
    ("01-08", "ENTITY", "Ben, who draws the maps"),
    ("01-10", "ENTITY", "Mia, your daughter"),
    ("01-10", "CONCEPT", "Mia is allergic to peanuts"),
    ("01-12", "ENTITY", "Priya, the backend engineer"),
    ("01-13", "CONCEPT", "School pickup is at 3:15"),
    ("01-15", "CONCEPT", "Switchback keeps its data in Postgres"),
    ("01-20", "EVENT", "The launch is on June 12"),
    ("01-20", "CONCEPT", "Ana is running the launch"),
    ("01-22", "CONCEPT", "The backup time is 2 am"),
    ("02-02", "PREFERENCE", "Ana prefers email to calls"),
    ("02-03", "BELIEF", "Hikers lose signal right where they need a map"),
    ("02-05", "CONCEPT", "The wifi password changes monthly"),
    ("02-10", "CONCEPT", "The Switchback price is $6 a month"),
    ("02-12", "PREFERENCE", "Ben works best in the mornings"),
    ("02-17", "CONCEPT", "Trail maps are saved to the phone for offline use"),
    ("02-24", "CONCEPT", "The team eats lunch at noon"),
    ("03-05", "PROCEDURE", "To ship: run the tests, tag the build, email Ana"),
    ("03-09", "EVENT", "The beta opened to 40 hikers"),
    ("03-16", "PREFERENCE", "Window seats are your favorite on trains"),
    ("03-24", "CONCEPT", "Beta hikers want elevation on every trail"),
    ("03-30", "CONCEPT", "The backup time is 3 am"),
    ("04-07", "CONCEPT", "School pickup is at 2:45"),
    ("04-14", "CONCEPT", "The Switchback price is $4 a month"),
    ("04-20", "CONCEPT", "The Cedar Falls trail is flat and four miles long"),
    ("04-22", "EVENT", "Ben mapped Cedar Falls"),
    ("04-28", "BELIEF", "A quiet launch beats a late one"),
    ("05-02", "EVENT", "The tomatoes went in the ground"),
    ("05-03", "CONCEPT", "The budget for launch ads is $1,500"),
    ("05-06", "EVENT", "Ben finished the elevation maps"),
    ("05-09", "PROCEDURE", "Water the tomatoes every other day"),
    ("05-12", "CONCEPT", "App store review takes about three days"),
    ("05-12", "EVENT", "The app store deadline is June 8"),
    ("05-20", "CONCEPT", "Rosa from Outdoors Weekly gets an early copy"),
    ("05-21", "PREFERENCE", "Rosa likes short emails with pictures"),
    ("05-28", "EVENT", "The launch is on June 26"),
    ("05-29", "EVENT", "The app store deadline is June 22"),
    ("05-30", "EVENT", "Mia's birthday party is on June 27"),
    ("06-01", "PREFERENCE", "Mia asked for a lemon birthday cake"),
    ("06-02", "PROCEDURE", "Lemon cake: two lemons, no nuts, 35 minutes in the oven"),
    ("06-04", "CONCEPT", "Priya is on call the week of the launch"),
    ("06-05", "CONCEPT", "Dad needs a flat trail for the family hike"),
    ("06-08", "EVENT", "The family hike is in September"),
]

# Links an assistant would add on top of the automatic ones: (from, to, type), by opening words.
LINKS = [
    ("Ana, who", "Switchback, the", "WORKS_ON"),
    ("Ben, who", "Switchback, the", "WORKS_ON"),
    ("Priya, the", "Switchback, the", "WORKS_ON"),
    ("Ana, who", "Ana prefers", "PREFERS"),
    ("Ben, who", "Ben works", "PREFERS"),
    ("Mia, your", "Mia is allergic", "RELATED_TO"),
    ("Mia, your", "School pickup is at 2:45", "RELATED_TO"),
    ("Switchback, the", "The launch is on June 26", "RELATED_TO"),
    ("Hikers lose", "Trail maps are", "CAUSED"),
    ("Beta hikers", "Ben finished", "CAUSED"),
    ("Dad needs", "The Cedar Falls", "RELATED_TO"),
    ("App store review", "The app store deadline is June 22", "RELATED_TO"),
    ("The app store deadline is June 22", "The launch is on June 26", "RELATED_TO"),
    ("Rosa likes", "Rosa from", "RELATED_TO"),
    ("Mia is allergic", "Lemon cake", "CAUSED"),
]

QUESTIONS = [
    "When is the launch?",
    "What goes in the lemon cake?",
    "Where could Dad go hiking?",
    "What's the price now?",
]


def build(path: Path) -> Graph:
    graph = Graph(path)
    ids: dict[str, str] = {}
    for day, kind, text in FACTS:
        report: dict = {}
        [ids[text]] = session.observe_many(text, NodeType(kind), graph, report=report)
        node, when = graph.get_node(ids[text]), f"2026-{day}T12:00:00+00:00"
        node.created_at = node.last_activated = when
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
    shutil.copy(ROOT / "captaincuttle" / "graph_view.js", docs / "graph-view.js")
    print(f"{len(data['nodes'])} facts, {len(data['links'])} links written to {docs}")


if __name__ == "__main__":
    main()
