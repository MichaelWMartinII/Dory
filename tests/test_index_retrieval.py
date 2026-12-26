"""Index-style retrieval: budgeted query, get, atomic observe, write-time dedup, update."""
from captaincuttle import session
from captaincuttle.schema import NodeType, EdgeType, ZONE_ARCHIVED


def _fill(graph, n=200):
    for i in range(n):
        session.observe(f"Fact number {i} about the Pellucid budget and card {i % 7}", NodeType.CONCEPT, graph)
    graph.save()


def test_query_respects_budget(graph):
    _fill(graph)
    out = session.query("Pellucid budget card", graph, budget_tokens=300)
    assert len(out) <= 300 * 4 + 400   # body within budget; footer lines are small
    assert "more matches past the budget" in out


def test_query_lines_carry_ids_that_get_expands(graph):
    nid = session.observe("Sam's dog is named Biscuit", NodeType.ENTITY, graph)
    graph.save()
    out = session.query("dog name", graph)
    assert f"#{nid}" in out
    full = session.get([nid], graph)
    assert "Biscuit" in full and nid in full


def test_query_does_not_dump_unrelated_preferences(graph):
    session.observe("Prefers Apache 2.0 licenses for models", NodeType.PREFERENCE, graph)
    session.observe("The Sound Guys mockups are hosted on Cloudflare Pages", NodeType.CONCEPT, graph)
    graph.save()
    out = session.query("Sound Guys mockups", graph)
    assert "Apache" not in out


def test_long_observe_is_split_and_nothing_is_truncated(graph):
    text = " ".join(f"Sentence {i} says the value of item {i} is {i * 3}." for i in range(80))
    assert len(text) > 3000
    ids = session.observe_many(text, NodeType.CONCEPT, graph)
    assert len(ids) > 5
    stored = " ".join(graph.get_node(i).content for i in ids)
    assert "item 79 is 237" in stored          # used to be cut off at 1,000 chars
    assert all(len(graph.get_node(i).content) <= session.ATOMIC_CHARS + 70 for i in ids)


def test_split_pieces_link_to_the_first_fact(graph):
    text = ("Bonsai is a 27B ternary model released this autumn and benchmarked on the M1 laptop.\n\n"
            "The PQ2_0 quantization beats the smaller PTQ1_0 file on the M1 for both speed and quality.\n\n"
            "Its chat template turns thinking on by default, so prompts must disable it explicitly.")
    ids = session.observe_many(text, NodeType.CONCEPT, graph)
    assert len(ids) == 3
    anchor = ids[0]
    for nid in ids[1:]:
        assert any(e.type == EdgeType.PART_OF and anchor in (e.source_id, e.target_id)
                   for e in graph.edges_for_node(nid))


def test_short_list_stays_with_its_lead_in():
    facts = session._split_facts(
        "Some context about the plan that is long enough to stand on its own as a sentence here.\n"
        "The pipeline is:\n1. find\n2. read\n3. build\n4. share\n\n"
        + "A closing paragraph that is long enough to force splitting. " * 4
    )
    assert any("The pipeline is:" in f and "find" in f and "share" in f for f in facts)


def test_table_rows_keep_their_header():
    facts = session._split_facts(
        "Hosting notes for the portfolio follow below, as of the cutover date in September.\n\n"
        "| Host | Needs Mac |\n|---|---|\n| relay.example.com | yes |\n| www.example.com | no |\n"
    )
    assert any("Host | Needs Mac" in f and "relay.example.com" in f for f in facts)


def test_duplicate_fact_is_reinforced_not_stored_twice(graph):
    a = session.observe("Rent is $1,875 paid by check", NodeType.CONCEPT, graph)
    graph.save()
    before = graph.get_node(a).activation_count
    b = session.observe("Rent is $1,875, paid by check.", NodeType.CONCEPT, graph)
    assert a == b
    assert graph.get_node(a).activation_count == before + 1


def test_correction_is_not_treated_as_duplicate(graph):
    a = session.observe("Elwin uses Qwen3-14B as its main model", NodeType.CONCEPT, graph)
    graph.save()
    b = session.observe("Elwin uses gemma4 e4b as its main model", NodeType.CONCEPT, graph)
    assert a != b


def test_update_supersedes_and_query_shows_current(graph):
    old = session.observe("Elwin's main model is Qwen3-14B", NodeType.CONCEPT, graph)
    graph.save()
    new = session.update(old, "Elwin's main model is gemma4 e4b", graph)
    graph.save()
    assert graph.get_node(old).zone == ZONE_ARCHIVED
    out = session.query("Elwin main model", graph)
    assert "gemma4" in out and f"#{new}" in out
    assert "replaces:" in out
    assert f"#{old}" not in out.split("replaces:")[0]


def test_bare_names_are_not_listed_as_facts(graph):
    session.observe("AllergyFind", NodeType.ENTITY, graph)
    session.observe("AllergyFind is deployed on Railway", NodeType.CONCEPT, graph)
    graph.save()
    out = session.query("AllergyFind", graph)
    fact_lines = [l for l in out.splitlines() if l.startswith("- [")]
    assert all("[ENTITY] AllergyFind  #" not in l for l in fact_lines)
    assert "Railway" in out


def test_tidy_splits_old_long_nodes_and_untidy_restores(graph):
    long_text = " ".join(f"Old fact {i} is recorded here for testing." for i in range(30))
    node = graph.add_node(NodeType.CONCEPT, long_text)     # written the old way, unsplit
    graph.save()
    dry = session.tidy(graph)
    assert dry["nodes_split"] == 1 and not dry["applied"]
    assert graph.get_node(node.id).content == long_text   # dry run changes nothing
    stats = session.tidy(graph, apply=True)
    graph.save()
    kept = graph.get_node(node.id)
    assert len(kept.content) < len(long_text)
    assert "original_content" not in kept.metadata   # no hidden copy erasure can't see
    assert stats["facts_created"] >= 3
    assert session.tidy(graph)["nodes_split"] == 0   # idempotent
    session.untidy(graph, apply=True)
    graph.save()
    assert " ".join(graph.get_node(node.id).content.split()) == " ".join(long_text.split())
    assert len(graph.all_nodes()) == 1
