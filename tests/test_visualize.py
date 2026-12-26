"""Tests for captaincuttle/visualize.py: the graph view."""
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from captaincuttle import session
from captaincuttle.schema import EdgeType, NodeType
from captaincuttle.visualize import graph_data, open_visualization, render_html

ROOT = Path(__file__).parent.parent
VIEW = ROOT / "captaincuttle" / "graph_view.js"


def test_page_holds_the_facts_and_links(graph):
    a = graph.add_node(NodeType.ENTITY, "project A")
    b = graph.add_node(NodeType.CONCEPT, "technology B")
    graph.add_edge(a.id, b.id, EdgeType.USES, weight=0.8)
    html = render_html(graph, zones=["active"])
    assert "project A" in html and "technology B" in html
    assert f'"source": "{a.id}", "target": "{b.id}"' in html


def test_empty_graph_still_renders(graph):
    assert '{"nodes": [], "links": []}' in render_html(graph)


@pytest.mark.parametrize("remote", [False, True])
def test_page_loads_nothing_from_the_web(graph, remote):
    graph.add_node(NodeType.CONCEPT, "spreading activation")
    html = render_html(graph, allow_remote_js=remote)
    assert not re.search(r"https?://|<link|<script[^>]+src|@import|url\((?!data:)", html)


def test_stored_text_cannot_break_out_of_the_script(graph):
    graph.add_node(NodeType.CONCEPT, "</script><img src=x onerror=alert(1)><!-- __DATA__ __QUESTIONS__")
    html = render_html(graph)
    assert "<img" not in html and "<!--" not in html
    assert html.count("</script>") == 2
    assert "__DATA__ __QUESTIONS__" in html


def test_replaced_facts_carry_their_date(graph):
    session.observe("The launch is on June 12", NodeType.EVENT, graph)
    graph.save()
    session.observe("The launch is on June 26", NodeType.EVENT, graph)
    old, new = sorted(graph_data(graph, ["active", "archived"])["nodes"], key=lambda n: n["text"])
    assert old["replaced"] and not new["replaced"]
    assert [n["text"] for n in graph_data(graph, ["active"])["nodes"]] == ["The launch is on June 26"]


def test_open_visualization_writes_the_file(tmp_path, graph):
    graph.add_node(NodeType.CONCEPT, "visualization test node")
    out = open_visualization(graph, output_path=tmp_path / "graph.html", open_browser=False)
    assert "visualization test node" in out.read_text(encoding="utf-8")


def test_home_page_uses_the_same_view():
    assert (ROOT / "docs" / "graph-view.js").read_text(encoding="utf-8") == VIEW.read_text(encoding="utf-8"), \
        "run python examples/demo_graph.py"


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_asking_in_the_browser_finds_what_the_program_finds(tmp_path, monkeypatch):
    """The view has its own copy of the search rules, so hold it to the real ones."""
    monkeypatch.syspath_prepend(str(ROOT / "examples"))
    monkeypatch.setattr("captaincuttle.vector.available", lambda: False)
    import demo_graph

    graph = demo_graph.build(tmp_path / "demo.db")
    questions = demo_graph.QUESTIONS + [
        "Ana", "who is allergic", "how do I reach Ana", "tomatoes", "backups", "What does Ben do?", "hike",
        "When do I pick up Mia from school?", "app store", "Who works on Switchback?", "elephants", "Rosa's pictures",
    ]
    (tmp_path / "in.json").write_text(json.dumps(
        {"data": graph_data(graph, ["active", "archived"]), "questions": questions, "now": time.time() * 1000}))
    run = subprocess.run(
        ["node", "-e", f"const ask = require({json.dumps(str(VIEW))}), x = JSON.parse(require('fs').readFileSync(process.argv[1]));"
         "console.log(JSON.stringify(x.questions.map(q => ask(x.data, q, x.now))))", str(tmp_path / "in.json")],
        capture_output=True, text=True, check=True)
    for question, browser in zip(questions, json.loads(run.stdout)):
        program = re.findall(r"  #(\w+)$", session.query(question, graph), re.M)
        assert browser[:3] == program[:3], question
        assert set(browser) == set(program), question


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_corrections_mark_only_what_changed():
    pairs = [
        ("The launch is on June 12", "The launch is on June 26"),
        ("The API rate limit is 100 requests", "The API rate limit is 250 requests"),
        ("We use llama for everything here", "Local models are handled by something else now"),
        ("The office is open", "The office is open on Fridays"),
    ]
    run = subprocess.run(
        ["node", "-e", f"const {{ correction }} = require({json.dumps(str(VIEW))});"
         "console.log(JSON.stringify(JSON.parse(process.argv[1]).map(p => correction(...p))))", json.dumps(pairs)],
        capture_output=True, text=True, check=True)
    assert json.loads(run.stdout) == [
        {"pre": "The launch is on", "was": "June 12", "now": "June 26", "post": ""},
        {"pre": "The API rate limit is", "was": "100", "now": "250", "post": "requests"},
        None,
        None,
    ]
