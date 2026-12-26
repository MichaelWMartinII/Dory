"""
The graph view: one HTML file you can open, search and keep.

Everything is inside the file. It loads nothing from the web, so a memory never
leaves the computer by being looked at.
"""

from __future__ import annotations

import base64
import json
import os
import re
import tempfile
import webbrowser
from pathlib import Path

from .graph import Graph
from .schema import ZONE_ACTIVE, ZONE_ARCHIVED

_PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Recordamur</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer">
<style>__FONTS__:root{color-scheme:dark}body{margin:0;background:#000}</style></head>
<body><main id="graph"></main>
<script>__SCRIPT__</script>
<script>recordamurGraph(document.getElementById("graph"), __DATA__, {full: true, intro: true, questions: __QUESTIONS__})</script>
</body></html>
"""


def _fonts() -> str:
    """The typeface, inside the page, so the map looks the same offline. Its license is in fonts/OFL.txt."""
    folder, css = Path(__file__).parent / "fonts", ""
    for name, style in (("stix-two-text", "normal"), ("stix-two-text-italic", "italic")):
        data = base64.b64encode((folder / f"{name}.woff2").read_bytes()).decode()
        css += f'@font-face{{font-family:"STIX Two Text";font-style:{style};font-weight:400 700;src:url(data:font/woff2;base64,{data})}}'
    return css


def _json(value) -> str:
    """JSON that is safe inside a <script>: stored text can never close the tag or start a comment."""
    return json.dumps(value, ensure_ascii=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def graph_data(graph: Graph, zones: list[str]) -> dict:
    """The facts in these zones and the links between them, as the view reads them."""
    nodes = [
        {
            "id": n.id,
            "text": n.content,
            "kind": n.type.value,
            "zone": n.zone,
            "salience": round(n.salience, 3),
            "created": n.created_at,
            "replaced": n.superseded_at,
            **({"by": n.metadata["by"]} if n.metadata.get("by") else {}),
        }
        for n in graph.all_nodes(zone=None)
        if n.zone in zones
    ]
    shown = {n["id"] for n in nodes}
    links = [
        {"source": e.source_id, "target": e.target_id, "type": e.type.value, "weight": round(e.weight, 3)}
        for e in graph.all_edges()
        if e.source_id in shown and e.target_id in shown
    ]
    return {"nodes": nodes, "links": links}


def render_html(
    graph: Graph,
    zones: list[str] | None = None,
    demo_queries: list[str] | None = None,
    allow_remote_js: bool = False,
) -> str:
    """The whole view as one HTML page, with replaced facts unless zones says otherwise.

    allow_remote_js is kept for old callers and does nothing.
    """
    script = (Path(__file__).parent / "graph_view.js").read_text(encoding="utf-8")
    # One pass, so text inside a memory that looks like a placeholder stays as it is.
    parts = {"FONTS": _fonts(), "SCRIPT": script, "DATA": _json(graph_data(graph, zones or [ZONE_ACTIVE, ZONE_ARCHIVED])), "QUESTIONS": _json(demo_queries or [])}
    return re.sub(r"__(FONTS|SCRIPT|DATA|QUESTIONS)__", lambda m: parts[m[1]], _PAGE)


def open_visualization(
    graph: Graph,
    output_path: Path | None = None,
    zones: list[str] | None = None,
    open_browser: bool = True,
    demo_queries: list[str] | None = None,
    allow_remote_js: bool = False,
) -> Path:
    """Write the graph view to a file and, unless told not to, open it in the browser."""
    html = render_html(graph, zones, demo_queries)
    if output_path is None:
        fd, tmp = tempfile.mkstemp(suffix=".html", prefix="recordamur_graph_")
        os.close(fd)
        output_path = Path(tmp)
    output_path.write_text(html, encoding="utf-8")
    if open_browser:
        webbrowser.open(output_path.resolve().as_uri())
    return output_path
