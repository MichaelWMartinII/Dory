"""
Regression tests for the 2026-11-02 quality review of index retrieval.

Each test names the failure it pins down. Grouped by where the bug lived:
consolidation, write-time dedup, ranking, search terms, erasure, splitting,
update/tidy, and the public surfaces.
"""
import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from captaincuttle import consolidation, erasure, session, store
from captaincuttle.graph import Graph
from captaincuttle.schema import EdgeType, NodeType, ZONE_ARCHIVED


def _ago(days: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()


# --- consolidation must not retire facts that are not corrections ----------

def test_table_rows_survive_consolidation(graph):
    """A 4-row card table used to come out of consolidation as 1 active row."""
    table = (
        "## Cards\n"
        "| Card | Balance | APR |\n|---|---|---|\n"
        "| Northwind | $4,300 | 24% |\n| Bluebird | $6,700 | 27% |\n"
        "| Juniper | $3,900 | 26% |\n| Harbor | $2,100 | 29% |\n"
    )
    ids = session.observe_many(table, NodeType.CONCEPT, graph)
    graph.save()
    assert len(ids) == 4
    consolidation.run(graph)
    assert all(graph.get_node(i).zone == "active" for i in ids)


def test_labelled_siblings_from_separate_writes_survive(graph):
    """v0.7 results were archived as 'replaced' by v0.8 results."""
    a = session.observe("v0.7.0: Haiku extract + MCP answer scored 84.2% on LongMemEval", NodeType.CONCEPT, graph)
    b = session.observe("v0.8-MCP: Sonnet extract + MCP answer scored 84.2% on LongMemEval", NodeType.CONCEPT, graph)
    graph.save()
    consolidation.run(graph)
    assert graph.get_node(a).zone == "active" and graph.get_node(b).zone == "active"


def test_numbered_events_are_not_corrections(graph):
    """40 'benchmark run N' events used to collapse into 1."""
    ids = [session.observe(f"Benchmark run {i} finished with flags set {i} on the M1", NodeType.EVENT, graph)
           for i in range(10, 20)]
    graph.save()
    consolidation.run(graph)
    assert sum(graph.get_node(i).zone == "active" for i in ids) == 10


def test_structural_edges_do_not_decay(graph):
    """PART_OF edges used to be pruned after ~33 idle days, orphaning facts."""
    ids = session.observe_many(
        "Jane Doe is a long-standing client of the firm and prefers to be contacted by email.\n\n"
        "She lives at 12 Oak Street in Springfield, next to the old library on Main Street.",
        NodeType.ENTITY, graph,
    )
    assert len(ids) == 2
    for e in graph.all_edges():
        e.last_activated = _ago(60)
    graph.save()
    consolidation.run(graph)
    assert any(e.type == EdgeType.PART_OF for e in graph.all_edges())


def test_core_is_capped(graph):
    for i in range(300):
        n = graph.add_node(NodeType.CONCEPT, f"distinct fact number {i} about topic {i}")
        n.activation_count = i
    graph._recompute_salience()
    consolidation.promote_core(graph)
    assert sum(n.is_core for n in graph.all_nodes()) <= consolidation.CORE_MAX


# --- write-time dedup must not swallow corrections ------------------------

LONG = ("Revolving card debt on the payoff plan was {v} on 2026-10-22, ordered Northwind then "
        "Bluebird then Juniper at about 900 dollars per month until it is cleared")


def test_changed_number_is_a_correction_not_a_duplicate(graph):
    old = session.observe(LONG.format(v="$18,420"), NodeType.CONCEPT, graph)
    graph.save()
    report = {}
    ids = session.observe_many(LONG.format(v="$19,055"), NodeType.CONCEPT, graph, report=report)
    assert ids[0] != old
    assert report["replaced"] == {ids[0]: old}
    assert graph.get_node(old).zone == ZONE_ARCHIVED


def test_negation_is_a_correction_not_a_duplicate(graph):
    old = session.observe("Elwin uses gemma4 e4b through Ollama for every chat turn on the laptop", NodeType.CONCEPT, graph)
    graph.save()
    new = session.observe("Elwin does not use gemma4 e4b through Ollama for every chat turn on the laptop", NodeType.CONCEPT, graph)
    assert new != old and graph.get_node(old).zone == ZONE_ARCHIVED


def test_rows_of_one_write_are_not_corrections_of_each_other(graph):
    text = "\n".join(f"- {LONG.format(v=f'${v},000')}" for v in (10, 11, 12))
    ids = session.observe_many(text, NodeType.CONCEPT, graph)
    assert all(graph.get_node(i).zone == "active" for i in ids)


# --- ranking --------------------------------------------------------------

def test_reading_does_not_reinforce(graph):
    nid = session.observe("Sam's primary model is Qwen3-14B", NodeType.CONCEPT, graph)
    graph.save()
    node = graph.get_node(nid)
    before = (node.activation_count, node.last_activated)
    for _ in range(5):
        session.query("primary model", graph)
    assert (node.activation_count, node.last_activated) == before


def test_correction_outranks_a_much_read_stale_fact(graph):
    old = session.observe("Sam's primary local model is Qwen3-14B for every project", NodeType.CONCEPT, graph)
    graph.get_node(old).created_at = _ago(120)
    graph.get_node(old).activation_count = 40
    graph.save()
    new = session.observe("Sam's primary local model is gemma4 e4b for every project", NodeType.CONCEPT, graph)
    graph.save()
    out = session.query("primary local model", graph)
    assert out.index(f"#{new}") < out.index(f"#{old}")
    assert f"may be outdated by #{new}" in out


def test_spread_neighbours_rank_below_direct_matches(graph):
    hit = graph.add_node(NodeType.CONCEPT, "The uptime Worker alerts only on down or degraded")
    hub = graph.add_node(NodeType.CONCEPT, "Hub watchdog restarts services silently")
    graph.add_edge(hit.id, hub.id, EdgeType.RELATED_TO, weight=1.0)
    graph.save()
    out = session.query("uptime worker alerts", graph)
    assert out.index(hit.id) < out.index(hub.id)


def test_superseded_versions_do_not_crowd_out_the_current_one(graph):
    nid = session.observe("The deploy target for the portfolio is Cloudflare Pages v1", NodeType.CONCEPT, graph)
    graph.save()
    for i in range(2, 27):
        nid = session.update(nid, f"The deploy target for the portfolio is Cloudflare Pages v{i}", graph)
    graph.save()
    assert f"#{nid}" in session.query("portfolio deploy target", graph)


def test_core_facts_show_even_when_nothing_matches(graph):
    n = graph.add_node(NodeType.PREFERENCE, "Always ask before git push")
    n.is_core = True
    graph.save()
    out = session.query("zzzqqq", graph)
    assert "Always ask before git push" in out


def test_stale_core_fact_is_not_always_known(graph):
    n = graph.add_node(NodeType.PREFERENCE, "Use MLX over llama.cpp on Apple Silicon")
    n.is_core = True
    n.created_at = n.last_activated = _ago(400)
    graph.save()
    assert "MLX" not in session.query("zzzqqq", graph)


def test_budget_counts_every_line(graph):
    for i in range(200):
        session.observe(f"Fact number {i} about the Pellucid budget and card {i % 7}", NodeType.CONCEPT, graph)
    graph.save()
    for budget in (200, 300, 800):
        out = session.query("Pellucid budget card", graph, budget_tokens=budget)
        assert len(out) <= budget * session._CHARS_PER_TOKEN


def test_pieces_reached_only_by_links_share_a_line(graph):
    paras = [f"Paragraph {i} of the archive note covers shelf {i} and its sealed contents in detail." for i in range(6)]
    paras[0] = "The zebra manifest lists every sealed repository on the external drive in order."
    ids = session.observe_many("\n\n".join(paras), NodeType.CONCEPT, graph)
    graph.save()
    assert len(ids) == 6
    out = session.query("zebra manifest", graph)
    lines = [l for l in out.splitlines() if l.startswith("- [")]
    assert len(lines) == 1 and "more from the same note" in lines[0]


def test_matching_pieces_keep_their_own_lines(graph):
    """A piece the search matched must never be folded into a sibling's line —
    it may be the one that holds the answer."""
    ids = session.observe_many(
        "What shipped in v0.5: Observer async extraction, summarizer fixes and dates.\n\n"
        "The Observer runs extraction on a ThreadPoolExecutor with max_workers=2 worker threads.",
        NodeType.CONCEPT, graph,
    )
    graph.save()
    out = session.query("Observer worker threads", graph)
    assert "max_workers=2" in out


def test_without_ids_for_prompt_injection(graph):
    session.observe("Biscuit is Sam's dog", NodeType.ENTITY, graph)
    graph.save()
    out = session.query("dog", graph, with_ids=False)
    assert "Biscuit" in out and "#" not in out and "memory_get" not in out


# --- search terms ---------------------------------------------------------

def test_stemmed_and_prefix_search(graph):
    a = graph.add_node(NodeType.CONCEPT, "Four mockups are live on Pages")
    b = graph.add_node(NodeType.CONCEPT, "Hindsight is the main competitive threat")
    graph.add_node(NodeType.CONCEPT, "Unrelated filler about gardening and tomatoes")
    graph.save()
    assert f"#{a.id}" in session.query("mockup", graph)
    assert f"#{b.id}" in session.query("main competitor", graph)


def test_prefix_star_survives_sanitising(graph):
    graph.add_node(NodeType.CONCEPT, "mockups are live")
    graph.save()
    assert store.search_fts("mock*", graph.path)


def test_version_strings_are_phrases(graph):
    v = graph.add_node(NodeType.EVENT, "Dory v1.2.0 released with contradiction supersession")
    for i in range(5):
        graph.add_node(NodeType.CONCEPT, f"Section {i} has 1 or 2 items and 0 errors")
    graph.save()
    out = session.query("v1.2.0", graph)
    first = [l for l in out.splitlines() if l.startswith("- [")][0]
    assert v.id in first


def test_stopword_query_matches_nothing(graph):
    graph.add_node(NodeType.CONCEPT, "This is in DC")
    graph.add_node(NodeType.CONCEPT, "It is what it is")
    graph.save()
    assert "no relevant memories" in session.query("how do I", graph)


def test_two_letter_acronyms_are_searchable(graph):
    n = graph.add_node(NodeType.CONCEPT, "Sam works at the city library in DC")
    graph.add_node(NodeType.CONCEPT, "The garden needs watering")
    graph.save()
    assert f"#{n.id}" in session.query("what is in DC", graph)


def test_old_index_is_migrated_to_stemmer(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE VIRTUAL TABLE nodes_fts USING fts5(id UNINDEXED, content, tags)")
    conn.commit()
    conn.close()
    g = Graph(path=path)
    g.add_node(NodeType.CONCEPT, "four mockups")
    g.save()
    sql = store._connect(path).execute("SELECT sql FROM sqlite_master WHERE name='nodes_fts'").fetchone()[0]
    assert "porter" in sql
    assert store.search_fts("mockup", path)


# --- erasure --------------------------------------------------------------

JANE = ("Jane Doe is a long-standing client of the firm and prefers to be contacted by email.\n\n"
        "She lives at 12 Oak Street in Springfield, next to the old library on Main Street.\n\n"
        "Her phone number is 555-0100 and she should only be called after six on weekdays.")


def test_forget_takes_the_whole_note(graph, db_path):
    session.observe_many(JANE, NodeType.ENTITY, graph)
    graph.save()
    erasure.forget(graph, "client of the firm")
    raw = str(sqlite3.connect(db_path).execute("SELECT * FROM nodes").fetchall())
    assert "555-0100" not in raw and "Oak Street" not in raw
    assert erasure.verify(db_path)["erasure_holds"]


def test_forget_only_matching_keeps_siblings(graph):
    ids = session.observe_many(JANE, NodeType.ENTITY, graph)
    graph.save()
    p = erasure.plan(graph, "555-0100", include_parts=False)
    assert len(p.node_ids) == 1 and len(ids) == 3


def test_metadata_text_is_matched_and_audited(graph, db_path):
    """A legacy tidy kept the original text in metadata, where forget missed it
    and verify() still said the erasure held."""
    n = graph.add_node(NodeType.CONCEPT, "Biscuit takes a daily medication")
    n.metadata["original_content"] = "Biscuit takes a daily medication called Zylexa for joints, 10mg"
    graph.save()
    p = erasure.plan(graph, "Zylexa")
    assert n.id in p.node_ids
    erasure.execute(graph, p)
    assert "Zylexa" not in str(sqlite3.connect(db_path).execute("SELECT * FROM nodes").fetchall())
    assert erasure.verify(db_path)["erasure_holds"]


def test_tidy_keeps_no_hidden_copy(graph):
    n = graph.add_node(NodeType.CONCEPT, " ".join(f"Old fact {i} is recorded here for testing." for i in range(30)))
    graph.save()
    session.tidy(graph, apply=True)
    assert all("original_content" not in x.metadata for x in graph.all_nodes(zone=None))


def test_observer_dedup_keeps_provenance(graph):
    """observe_many's dedup handed an existing node back to the Observer, which
    then overwrote its source_obs_ids as if it were new."""
    from captaincuttle.pipeline.observer import Observer

    obs = Observer(graph=graph, session_id="s1")
    obs._write({"nodes": [{"type": "CONCEPT", "content": "Rent is $1,875 paid by check", "confidence": 0.97}]},
               source_obs_ids=["obsA"])
    graph.save()
    obs.session_id = "s2"
    obs._write({"nodes": [{"type": "CONCEPT", "content": "Rent is $1,875, paid by check.", "confidence": 0.97}]},
               source_obs_ids=["obsB"])
    nodes = graph.all_nodes()
    assert len(nodes) == 1
    assert set(nodes[0].metadata["source_obs_ids"]) == {"obsA", "obsB"}
    assert set(nodes[0].metadata["sessions_seen"]) == {"s1", "s2"}


# --- splitting ------------------------------------------------------------

def test_code_fence_is_not_parsed_as_markdown():
    facts = session._split_facts(
        "## Deploy\nRun the build first, then push to main and wait for the edge to update.\n\n"
        "```bash\n# build first\nnpm run build\n```\n\n"
        "After that, check the site loads and the uptime Worker reports it as up again."
    )
    assert any("```bash\n# build first\nnpm run build\n```" in f for f in facts)
    assert all(f.startswith("Deploy") for f in facts)


def test_enumerations_are_not_split():
    facts = session._split_facts(
        "Two Pellucid sync bugs were fixed on 2026-06-27 after a long debugging session with Plaid: "
        "(1) pending transactions were counted twice in the monthly totals, (2) Northwind account transfers "
        "were counted as income in the dashboard, which inflated the savings rate badly for months."
    )
    assert not any(f.startswith("Northwind account transfers") for f in facts)


def test_cjk_and_unbroken_text_split_without_loss():
    text = "これは日本語の文です。" * 60
    facts = session._split_facts(text)
    assert len(facts) > 1 and all(len(f) <= session.ATOMIC_CHARS + 10 for f in facts)
    assert "".join(facts).count("これは日本語の文です。") == 60


def test_frontmatter_is_dropped():
    facts = session._split_facts(
        "---\nname: x\nmetadata:\n  type: project\n---\n\nThe real fact is here and it is long enough "
        "to matter on its own as a memory.\n\nA second paragraph keeps it above the split limit for "
        "this test to exercise the splitter fully and properly."
    )
    assert not any("metadata" in f or "name: x" in f for f in facts)


def test_short_fragments_join_the_fact_before_them():
    facts = session._split_facts(
        "The migration to Cloudflare Pages moved all three static demos off the laptop for good.\n\n"
        "It went fine.\n\n"
        "The uptime Worker now checks every monitored site from outside the house every five minutes."
    )
    assert not any(f.strip() == "It went fine." for f in facts)


def test_pieces_carry_the_subject():
    facts = session._split_facts(
        "ElwinRansom — local AI companion running on the M1 laptop for Sam. Models: Qwen3-14B "
        "(primary LLM), faster-whisper for STT, Kokoro for TTS. Voice I/O, vision, Telegram bot, SQLite "
        "memory, daily briefing alarm at 6:30. No cloud anywhere in the stack. It runs as launchd services "
        "and restarts itself via the Hub watchdog when it crashes overnight."
    )
    assert len(facts) > 1 and all("ElwinRansom" in f for f in facts)


# --- update ---------------------------------------------------------------

def test_update_rejects_empty(graph):
    nid = session.observe("A fact", NodeType.CONCEPT, graph)
    with pytest.raises(ValueError):
        session.update(nid, "   ", graph)


def test_update_of_superseded_id_follows_to_current(graph):
    a = session.observe("The plan is version one", NodeType.CONCEPT, graph)
    b = session.update(a, "The plan is version two", graph)
    c = session.update(a, "The plan is version three", graph)   # stale id
    active = [n for n in graph.all_nodes() if "The plan is" in n.content]
    assert [n.id for n in active] == [c]
    assert graph.get_node(b).zone == ZONE_ARCHIVED


def test_update_unknown_id_message_has_no_quotes(graph):
    with pytest.raises(KeyError) as e:
        session.update("nope", "x", graph)
    assert e.value.args[0] == "no memory with id nope"


# --- concurrency ----------------------------------------------------------

def test_stale_writer_cannot_unarchive(db_path):
    g1 = Graph(path=db_path)
    nid = session.observe("Old value of the setting is 5", NodeType.CONCEPT, g1)
    g1.save()
    g2 = Graph(path=db_path)              # a long-lived second process
    session.update(nid, "New value of the setting is 6", g1)
    g1.save()
    g2.get_node(nid).activation_count += 1
    g2._dirty = True
    g2.save()                              # stale copy still thinks nid is active
    assert Graph(path=db_path).get_node(nid).zone == ZONE_ARCHIVED


def test_decayer_never_restores_a_superseded_fact(graph):
    old = session.observe("The plan is version one of the payoff schedule", NodeType.CONCEPT, graph)
    session.update(old, "The plan is version two of the payoff schedule", graph)
    graph.get_node(old).last_activated = _ago(0.1)     # recently looked at
    graph.get_node(old).activation_count = 50
    graph.save()
    consolidation.run(graph)
    assert graph.get_node(old).zone == ZONE_ARCHIVED


def test_short_match_is_not_reported_as_a_miss(tmp_path):
    from pathlib import Path
    from captaincuttle.graph import Graph
    from captaincuttle import session
    from captaincuttle.schema import NodeType
    g = Graph(path=Path(tmp_path) / "m.db")
    session.observe("Biscuit is the dog", NodeType.ENTITY, g)
    g.save()
    out = session.query("dog", g)
    assert "Biscuit" in out
    assert "no memories matched" not in out
