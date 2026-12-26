"""Telling a changed value from a different fact."""
import pytest

from recordamur.graph import Graph
from recordamur.pipeline.reflector import Reflector
from recordamur.schema import NodeType, ZONE_ACTIVE, ZONE_ARCHIVED
from recordamur.session import observe
from recordamur.values import corrects, value_changed


@pytest.mark.parametrize("old, new", [
    ("The API rate limit is 100 requests per minute", "The API rate limit is now 250 requests per minute"),
    ("The deadline is June 30", "The deadline is September 30"),
    ("The deadline is June 30", "The deadline is 2027-01-15"),
    ("Sam has 2 dogs", "Sam has 3 dogs"),
    ("Rent is $1,200 a month", "Rent is $1,350 a month"),
    ("The latest version is v1.2.0", "The latest version is v1.3.0"),
    ("Standup is at 9:30 am", "Standup is at 10:00 am"),
    ("The lease ends in March 2027", "The lease ends in May 2027"),
    ("staging-db runs Postgres 15 on port 5432", "staging-db runs Postgres 16 on port 5432"),
    ("The v3 launch is on March 10", "The v3 launch is on March 24"),
    ("The canary gets 5% of traffic", "The canary gets 10% of traffic"),
    ("The gateway retries 3 times", "The gateway retries 5 times"),
    ("Sam uses Postgres", "Sam no longer uses Postgres"),
])
def test_correction(old, new):
    assert corrects(new, old)


@pytest.mark.parametrize("a, b", [
    ("Room 101 has a projector", "Room 102 has a projector"),
    ("The budget is $500 for April", "The budget is $500 for May"),
    ("The budget is $500 for April", "The budget is $600 for May"),
    ("Latency is 40 ms on server 1", "Latency is 40 ms on server 2"),
    ("Precision at 5 is 0.4", "Precision at 10 is 0.6"),
    ("Lunch was $12", "Lunch was $15"),
    ("Sam has a meeting on June 3", "Sam has a meeting on June 17"),
    ("The API rate limit is 100", "The upload limit is 250"),
    ("Sam has 2 dogs", "Sam has 2 dogs"),
    ("Backups run on db-1 at 2 am", "Backups run on db-2 at 2 am"),
    ("The v3 launch is on March 10", "The v4 launch is on March 10"),
    ("The v3 launch is on March 10", "The v4 launch is on March 24"),
    ("The report runs on Monday", "The report runs on Tuesday"),
    ("Sam may visit", "Sam may march"),
])
def test_not_a_correction(a, b):
    assert not corrects(b, a)


def test_events_are_corrected_only_when_they_are_plans():
    assert corrects("The migration deadline is end of Q3", "The migration deadline is end of Q2", event=True)
    assert not corrects("Benchmark run is 17", "Benchmark run is 16", event=True)


def test_value_changed_sees_months():
    assert value_changed("due June 30", "due September 30")
    assert not value_changed("costs $1,200.", "costs $1200")


@pytest.fixture
def graph(tmp_path):
    return Graph(tmp_path / "v.db")


def write(graph, text, kind=NodeType.CONCEPT):
    nid = observe(text, kind, graph)
    graph.save()
    return graph.get_node(nid)


def test_short_correction_replaces_on_write(graph):
    old = write(graph, "The API rate limit is 100 requests")
    new = write(graph, "The API rate limit is 250 requests")
    assert (old.zone, new.zone) == (ZONE_ARCHIVED, ZONE_ACTIVE)


def test_moved_deadline_event_replaces_on_write(graph):
    old = write(graph, "The migration deadline is end of Q2", NodeType.EVENT)
    write(graph, "The migration deadline is end of Q3", NodeType.EVENT)
    assert old.zone == ZONE_ARCHIVED


def test_repeat_of_a_corrected_value_is_reinforced_not_restored(graph):
    write(graph, "Sam has 2 dogs")
    new = write(graph, "Sam has 3 dogs")
    assert write(graph, "Sam has 3 dogs").id == new.id
    assert len(graph.all_nodes()) == 1


def test_long_fact_with_a_new_month_is_not_dropped(graph):
    text = ("The data team signed the storage vendor contract covering backups, archives, exports, "
            "audits and support, renewing on {} 30")
    old = write(graph, text.format("June"))
    new = write(graph, text.format("September"))
    assert new.id != old.id and "September" in new.content


def test_consolidation_does_not_merge_changed_values(graph):
    text = "The nightly export job for the finance team writes its report to the shared bucket by the end of {}"
    a = graph.add_node(NodeType.CONCEPT, text.format("Q2"))
    b = graph.add_node(NodeType.CONCEPT, text.format("Q3"))
    a.salience = 1.0
    Reflector(graph).run()
    assert graph.get_node(b.id) is not None and b.zone == ZONE_ACTIVE


def test_consolidation_settles_an_existing_pair(graph):
    a = graph.add_node(NodeType.EVENT, "The launch target is June 30")
    b = graph.add_node(NodeType.EVENT, "The launch target is September 30")
    Reflector(graph).run()
    assert (a.zone, b.zone) == (ZONE_ARCHIVED, ZONE_ACTIVE)
