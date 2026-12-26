from __future__ import annotations

import re

from .graph import Graph
from .schema import NodeType, EdgeType, ZONE_ARCHIVED, new_id, now_iso
from . import activation as act
from . import consolidation
from . import store
from .sanitize import sanitize_node_content
from .values import corrects, value_changed

_STOPWORDS = frozenset({
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "have", "has",
    "had", "do", "does", "did", "will", "would", "should", "may", "might",
    "can", "could", "to", "of", "in", "on", "at", "for", "with", "by", "from",
    "as", "and", "or", "but", "not", "this", "that", "it", "its", "also",
    "more", "than", "just", "very", "all", "any", "one", "two", "get",
    "use", "uses", "used", "using", "new", "add", "adds", "added",
})


def _key_terms(content: str, n: int = 12) -> str:
    """Extract up to n meaningful terms from content for FTS querying."""
    words = re.findall(r"[a-zA-Z]\w*", content)
    seen: set[str] = set()
    result = []
    for w in words:
        lo = w.lower()
        if len(lo) >= 3 and lo not in _STOPWORDS and lo not in seen:
            seen.add(lo)
            result.append(lo)
            if len(result) >= n:
                break
    return " ".join(result)


def _parse_session_date(content: str) -> str:
    """Extract YYYY-MM-DD from SESSION content like '[2023-04-10] Session: ...'"""
    m = re.match(r"\[(\d{4}-\d{2}-\d{2})\]", content.strip())
    return m.group(1) if m else "9999-99-99"  # unknown dates sort last






# ---------------------------------------------------------------------------
# Retrieval: a ranked, budgeted index — like a markdown memory index, but
# filtered to what is relevant.  One line per fact, each with an id that
# ``get()`` expands.  Nothing is included just because of its type.
# ---------------------------------------------------------------------------

DEFAULT_BUDGET_TOKENS = 800
LINE_CHARS = 220          # a listed fact is cut here; memory_get returns the full text
CORE_LINES = 5            # always-known facts shown even when the topic misses them
CORE_MAX_AGE_DAYS = 180   # a core fact not written or reinforced in this long is not "always known"
SCORE_DROPOFF = 0.3       # past MIN_LINES, stop listing once a score falls below this share of the best
MIN_LINES = 5
_CHARS_PER_TOKEN = 4
_FOOTER = "(Lines are trimmed; memory_get(<id>) returns a memory's full text and links.)"


def _clip(text: str, n: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _is_label(node) -> bool:
    """A bare name ("AllergyFind", "Elwin Ransom"): a hub for activation, no information to list."""
    return node.type == NodeType.ENTITY and len(node.content.split()) <= 4 and not re.search(r"[:=.,;]", node.content)


def _days_old(iso: str | None) -> float:
    from datetime import datetime, timezone
    if not iso:
        return 1e9
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 86400)
    except Exception:
        return 1e9


def _freshness(node) -> float:
    """1.0 for a fact written today, halving every 60 days. Based on when the
    fact was written, never on when it was last read."""
    return 0.5 ** (_days_old(node.created_at) / 60.0)


def _write_groups(graph: Graph) -> dict[str, str]:
    """node id → id of the first fact of the write it was split from."""
    groups: dict[str, str] = {}
    for edge in graph.all_edges():
        if edge.type == EdgeType.PART_OF:
            groups[edge.source_id] = edge.target_id
    return groups


def _snippet(content: str, terms: set[str], n: int = LINE_CHARS) -> str:
    """The opening of a memory, plus the sentence that best matches the query when the opening misses it."""
    text = " ".join(content.split())
    if len(text) <= n or not terms:
        return _clip(text, n)
    sentences = [x for x in re.split(r"(?<=[.!?;:])\s+|\s+[—–]\s+|\s+-\s+", text) if x]
    def score(x: str) -> int:
        return len(_terms(x) & terms)
    head = _clip(text, n)
    if not sentences or score(head) >= max(score(x) for x in sentences):
        return head
    best = max(sentences[1:] or sentences, key=score)
    lead = _clip(sentences[0], max(40, n // 3))
    return _clip(f"{lead} … {best}", n)


def _node_line(
    node, graph: Graph, replaced: dict, reference_date: str = "",
    terms: set[str] | None = None, with_ids: bool = True, siblings: list[str] = (),
) -> str:
    hints = []
    if node.type.value in ("EVENT", "SESSION", "SESSION_SUMMARY"):
        d = node.metadata.get("event_date") or node.metadata.get("session_date") or act._fmt_date(node.created_at)
        if d:
            hints.append(str(d))
    if reference_date and node.metadata.get("start_date"):
        dur = act._compute_duration_hint(node.metadata["start_date"], reference_date)
        if dur:
            hints.append(dur)
    count = node.metadata.get("occurrence_count", 0)
    if count and count > 1:
        hints.append(f"×{count}")
    if node.metadata.get("amount"):
        hints.append(str(node.metadata["amount"]))
    hint = f" ({', '.join(hints)})" if hints else ""
    line = f"- [{node.type.value}]{hint} {_snippet(node.content, terms or set())}"
    old = replaced.get(node.id)
    if old is not None:
        when = act._fmt_date(old.superseded_at)
        line += f" — replaces: \"{_clip(old.content, 80)}\"" + (f" (until {when})" if when else "")
    if node.metadata.get("by"):
        line += f" — {'changed' if old is not None else 'saved'} by {node.metadata['by']}, {act._fmt_date(node.created_at)}"
    if not with_ids:
        return line
    line += f"  #{node.id}"
    if siblings:
        line += f" (+{len(siblings)} more from the same note: " + " ".join(f"#{s}" for s in siblings[:4])
        line += " …)" if len(siblings) > 4 else ")"
    return line


def _serialize_index(
    scores: dict[str, float],
    graph: Graph,
    budget_tokens: int = DEFAULT_BUDGET_TOKENS,
    reference_date: str = "",
    topic: str = "",
    with_ids: bool = True,
    outdated: dict[str, str] | None = None,
    direct: set[str] | None = None,
) -> str:
    outdated = outdated or {}
    direct = direct if direct is not None else set(scores)
    replaced: dict = {}
    for edge in graph.all_edges():
        if edge.type == EdgeType.SUPERSEDES:
            old = graph.get_node(edge.target_id)
            if old is not None and old.zone != "active":
                replaced[edge.source_id] = old

    budget = max(200, budget_tokens) * _CHARS_PER_TOKEN
    head = "## Relevant memories (most relevant first)"
    # Headers, footer and the overflow note all count against the budget.
    used = len(head) + 1 + (len(_FOOTER) + 1 if with_ids else 0) + 80
    terms = _terms(topic)
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best = ranked[0][1] if ranked else 0.0
    groups = _write_groups(graph)

    # Pieces split from one write that were only pulled in by activation share
    # the line of their best-ranked sibling, listed by id, so a 30-piece note
    # cannot fill the budget.  A piece the search itself matched always gets
    # its own line — it may be the one holding the answer.
    entries: list[tuple[object, list[str]]] = []
    by_group: dict[str, list[str]] = {}
    labels: list = []
    dropped = 0
    for node_id, score in ranked:
        node = graph.get_node(node_id)
        if node is None or node.zone != "active":
            continue
        if _is_label(node):
            labels.append(node)
            continue
        g = groups.get(node_id, node_id)
        if g in by_group and node_id not in direct:
            by_group[g].append(node_id)
            continue
        if len(entries) >= MIN_LINES and score < SCORE_DROPOFF * best:
            dropped += 1
            continue
        if g in by_group:
            entries.append((node, []))          # a direct match from a group already listed
        else:
            by_group[g] = []
            entries.append((node, by_group[g]))

    lines: list[str] = []
    shown: set[str] = set()
    overflow = 0
    for node, siblings in entries:
        line = _node_line(node, graph, replaced, reference_date, terms, with_ids, siblings)
        if node.id in outdated:
            newer = outdated[node.id]
            line += f" [may be outdated by #{newer}]" if with_ids else " [may be outdated by a newer memory]"
        if used + len(line) + 1 > budget:
            overflow += 1
            continue
        lines.append(line)
        used += len(line) + 1
        shown.add(node.id)
        shown.update(siblings)

    core = sorted(
        (
            n for n in graph.all_nodes()
            if n.is_core and n.id not in shown and not _is_label(n)
            and min(_days_old(n.created_at), _days_old(n.last_activated)) <= CORE_MAX_AGE_DAYS
        ),
        key=lambda n: -n.salience,
    )[:CORE_LINES]
    core_lines = []
    if core:
        used += len("## Always-known") + 2
    for n in core:
        line = _node_line(n, graph, replaced, reference_date, with_ids=with_ids)
        if used + len(line) + 1 > budget:
            break
        core_lines.append(line)
        used += len(line) + 1

    # Bare names are listed once, compactly, unless a shown fact already names them.
    shown_text = " ".join(lines + core_lines).lower()
    names: dict[str, str] = {}
    for n in labels:
        key = n.content.strip().lower()
        if key not in shown_text and key not in names:
            names[key] = f"{_clip(n.content, 40)}" + (f" #{n.id}" if with_ids else "")
    names_line = ""
    if names:
        room = max(0, min(400, budget - used))
        if room >= 60:
            names_line = _clip("Also matched: " + ", ".join(names.values()), room)

    if not lines and not core_lines and not names_line:
        return "(no relevant memories found)"

    out = []
    if lines:
        out.append(head)
        out.extend(lines)
    elif not names_line:
        out.append("(no memories matched this topic)")
    if names_line:
        out.append(names_line)
    if core_lines:
        out.append("\n## Always-known")
        out.extend(core_lines)
    if overflow:
        out.append(f"\n(+{overflow} more matches past the budget — query a narrower topic to see them)")
    if with_ids:
        out.append(_FOOTER)
    return "\n".join(out)


def get(node_ids: list[str], graph: Graph) -> str:
    """Full text, dates and direct links for the given node ids."""
    blocks = []
    for raw in node_ids:
        nid = raw.strip().lstrip("#")
        node = graph.get_node(nid)
        if node is None:
            blocks.append(f"#{nid}: not found")
            continue
        head = f"#{node.id} [{node.type.value}] {node.zone}, created {act._fmt_date(node.created_at)}"
        if node.metadata.get("by"):
            head += f" by {node.metadata['by']}"
        if node.metadata.get("also"):
            head += f", also saved by {', '.join(node.metadata['also'])}"
        if node.superseded_at:
            head += f", superseded {act._fmt_date(node.superseded_at)}"
        parts = [head, node.content]
        links = []
        for edge in graph.edges_for_node(node.id):
            other_id = edge.target_id if edge.source_id == node.id else edge.source_id
            other = graph.get_node(other_id)
            if other is None or edge.type == EdgeType.CO_OCCURS and other.zone != "active":
                continue
            arrow = "→" if edge.source_id == node.id else "←"
            links.append((edge.weight, f"  {arrow} {edge.type.value} #{other.id} [{other.type.value}] {_clip(other.content, 120)}"))
        if links:
            links.sort(key=lambda x: -x[0])
            parts.append("Links:")
            parts.extend(l for _, l in links[:12])
        blocks.append("\n".join(parts))
    return "\n\n".join(blocks) if blocks else "(no ids given)"


_HUB_MAX_CHARS = 30
_HUB_MAX_WORDS = 3


def _hub_name(node) -> str | None:
    """
    The name a short fact stands for, if it is one: "AllergyFind", "SQLite",
    "Project: Pellucid — personal finance tracker…" → "Pellucid".

    These name-only facts are what other facts mention, so they are what a new
    fact should be linked to.
    """
    if node.zone != "active" or node.type not in (NodeType.ENTITY, NodeType.CONCEPT):
        return None
    text = node.content.strip()
    if node.type == NodeType.CONCEPT and len(text) > _HUB_MAX_CHARS:
        return None
    name = re.sub(r"^Project:\s*", "", text).split(" — ")[0].split(":")[0].strip()
    if not (2 < len(name) <= _HUB_MAX_CHARS) or len(name.split()) > _HUB_MAX_WORDS:
        return None
    return name


def _names_in(content: str, name: str) -> bool:
    """
    Whether content mentions name as a whole word. A name written with capitals
    must match them, so the project "Agent" is not found in "agent memory".
    """
    flags = re.IGNORECASE if name == name.lower() else 0
    return re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", content, flags) is not None


def _link_terms(content: str, n: int) -> set[str]:
    """Key words for linking, leaving out file paths and URLs, whose words
    ("users", "repo") are shared by facts about unrelated things."""
    return set(_key_terms(re.sub(r"\S*/\S*", " ", content), n).split())


def _auto_link(new_node_id: str, content: str, graph: Graph, max_links: int = 5, weight: float = 0.5) -> int:
    """
    Link a new fact to what it is about. Returns the number of links made.

    First, every project, person or tool the fact names: a short fact such as
    "AllergyFind" or "SQLite" that the new one mentions. Failing that, up to
    three facts found by full-text search that share at least two of its key
    words. One shared word used to be enough, which tied facts together by
    words like "time" and "prompt".
    """
    linked = 0
    hubs: dict[str, object] = {}
    for node in graph.all_nodes():
        if node.id == new_node_id:
            continue
        name = _hub_name(node)
        if name and _names_in(content, name):
            best = hubs.get(name.lower())
            if best is None or len(node.content) < len(best.content):
                hubs[name.lower()] = node
    for node in sorted(hubs.values(), key=lambda n: len(n.content))[:max_links]:
        graph.add_edge(new_node_id, node.id, EdgeType.CO_OCCURS, weight=weight)
        linked += 1
    if linked:
        return linked

    mine = _link_terms(content, 12)
    if not mine:
        return 0
    # FTS5 defaults to AND; use OR so any matching term finds a candidate
    or_query = " OR ".join(mine)
    candidates = store.search_fts(or_query, graph.path, limit=max_links + 5, active_only=True)
    for candidate_id in candidates:
        if candidate_id == new_node_id or candidate_id not in graph._nodes:
            continue
        shared = mine & _link_terms(graph._nodes[candidate_id].content, 40)
        if len(shared) < 2:
            continue
        graph.add_edge(new_node_id, candidate_id, EdgeType.CO_OCCURS, weight=weight)
        linked += 1
        if linked >= min(3, max_links):
            break
    return linked


def relink(graph: Graph, apply: bool = False) -> dict:
    """
    Link current facts that are linked to nothing, by the rule new facts use.

    Older versions deleted a link about three weeks after its last use, so a
    graph kept for months is mostly loose facts. With apply=False nothing is
    changed: the graph is relinked and then reloaded from disk.
    """
    loose = [n for n in graph.all_nodes() if n.zone == "active" and not graph.edges_for_node(n.id)]
    links = 0
    examples = []
    for node in loose:
        made = _auto_link(node.id, node.content, graph)
        links += made
        if made and len(examples) < 5:
            others = [e.target_id if e.source_id == node.id else e.source_id for e in graph.edges_for_node(node.id)]
            examples.append((node.id, _clip(node.content, 60), [_clip(graph.get_node(o).content, 30) for o in others[:3]]))
    still = sum(1 for n in loose if not graph.edges_for_node(n.id))
    if not apply:
        graph._load()
    return {"loose": len(loose), "links": links, "still_loose": still, "examples": examples}


def query(
    topic: str,
    graph: Graph,
    reference_date: str = "",
    budget_tokens: int = DEFAULT_BUDGET_TOKENS,
    with_ids: bool = True,
) -> str:
    """
    Return a ranked, budgeted index of the memories relevant to ``topic``.

    Search (BM25 + vectors when available) finds seed nodes, spreading
    activation pulls in what they connect to (ranked below the direct
    matches), and a keyword sweep catches older matches.  Newer facts get a
    small boost so a correction outranks what it corrects.  Reading never
    reinforces a memory.  Results are one trimmed line each, most relevant
    first, and stop at ``budget_tokens``.  ``get()`` expands any id.

    with_ids=False drops the ``#id`` handles and the memory_get footer, for
    callers that paste the result into a prompt with no memory_get tool.
    reference_date: ISO date used as "today" for duration hints.
    """
    seeds = act.find_seeds(topic, graph)
    scores: dict[str, float] = {}
    direct: set[str] = set(seeds)
    if seeds:
        top = seeds[:8]
        activated = act.spread(top, graph, record=False)
        # Something reached only through an edge ranks below every direct match.
        scores = {nid: 0.6 * v for nid, v in activated.items() if nid not in top}
        for rank, sid in enumerate(top):
            scores[sid] = 1.0 - 0.03 * rank
        for rank, sid in enumerate(seeds[8:]):
            scores[sid] = max(scores.get(sid, 0.0), max(0.3, 0.75 - 0.02 * rank))

    fts_q = act._fts_query(topic, n=6)
    if fts_q:
        for node_id in store.search_fts(fts_q, graph.path, limit=50, active_only=True):
            direct.add(node_id)
            if node_id not in scores:
                node = graph.get_node(node_id)
                if node and node.zone == "active":
                    scores[node_id] = 0.2 + 0.1 * node.salience

    for node_id in list(scores):
        node = graph.get_node(node_id)
        if node is not None:
            scores[node_id] += 0.08 * node.salience + 0.04 * _freshness(node)

    outdated = _flag_conflicts(scores, graph)

    return _serialize_index(
        scores, graph, budget_tokens=budget_tokens, reference_date=reference_date,
        topic=topic, with_ids=with_ids, outdated=outdated, direct=direct,
    )


CONFLICT_WINDOW = 15


def _flag_conflicts(scores: dict[str, float], graph: Graph) -> dict[str, str]:
    """
    Among the top results, find pairs that look like two values for the same
    thing ("primary model is Qwen3-14B" / "primary model is gemma4").  The
    newer one is ranked above the older, and the older is returned as
    {old_id: new_id} so its line can say it may be outdated.  Consolidation
    settles these for good; this covers the time before it runs.
    """
    from .pipeline.reflector import likely_conflict
    top = [
        graph.get_node(nid) for nid, _ in sorted(scores.items(), key=lambda kv: -kv[1])
    ]
    top = [n for n in top if n is not None and n.zone == "active" and not _is_label(n)][:CONFLICT_WINDOW]
    groups = _write_groups(graph)
    outdated: dict[str, str] = {}
    for i, a in enumerate(top):
        for b in top[i + 1:]:
            if a.id in outdated or b.id in outdated:
                continue
            if not likely_conflict(a, b, groups):
                continue
            old, new = (a, b) if a.created_at < b.created_at else (b, a)
            if old.created_at == new.created_at:
                continue
            outdated[old.id] = new.id
            if scores[old.id] >= scores[new.id]:
                scores[new.id], scores[old.id] = scores[old.id], scores[new.id]
    return outdated


ATOMIC_CHARS = 240        # a stored fact longer than this is split
DUPLICATE_JACCARD = 0.9   # term overlap at which a new fact is treated as one we already have
FRAGMENT_CHARS = 60       # a split piece shorter than this joins the fact before it

_SENTENCE_END = re.compile(r"(?<=[.!?;])\s+(?=[A-Z0-9\"'(\[*`])|(?<=[。！？；])")
_ITEM_START = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
_HEADING = re.compile(r"^\s*#{1,6}\s+(.*)$")
_FENCE = re.compile(r"^\s*(```|~~~)")
_FRONTMATTER = re.compile(r"\A---\s*\n.*?\n---\s*(?:\n|\Z)", re.S)
_CODE = "\x00CODE{}\x00"
_SUBJECT = re.compile(
    r"^\**([A-Z][\w.&/+'-]*(?: [A-Z0-9][\w.&/+'-]*){0,3})\**\s*(?:[:—–(]|\s-\s|\s(?:is|are|was|uses|has|runs)\b)"
)


def _pack_list(lead: str, items: list[str]) -> list[str]:
    """Pack short list items together under their lead-in line; long items stand alone."""
    group, out = "", []
    if lead.endswith(":"):
        sentences = _SENTENCE_END.split(lead)
        group = sentences[-1].strip()
        prose = " ".join(sentences[:-1]).strip()
        if prose:
            out.append(prose)
    elif lead:
        out.append(lead)
    buf: list[str] = []

    def emit():
        if buf:
            out.append(f"{group} {'; '.join(buf)}".strip())
            buf.clear()

    for it in items:
        if len(it) > ATOMIC_CHARS // 2:
            emit()
            out.append(f"{group} {it}".strip())
            continue
        if buf and len(group) + 2 * len(buf) + sum(map(len, buf)) + len(it) > ATOMIC_CHARS:
            emit()
        buf.append(it)
    emit()
    return out


def _protect_code(text: str) -> tuple[str, list[str]]:
    """Swap fenced code blocks for placeholders so nothing inside them is read
    as a heading, list or paragraph break.  Unclosed fences run to the end."""
    blocks: list[str] = []
    out: list[str] = []
    fence: list[str] | None = None
    for line in text.splitlines():
        if fence is None and _FENCE.match(line):
            fence = [line]
            continue
        if fence is not None:
            fence.append(line)
            if _FENCE.match(line):
                blocks.append("\n".join(fence))
                out.append(_CODE.format(len(blocks) - 1))
                fence = None
            continue
        out.append(line)
    if fence is not None:
        blocks.append("\n".join(fence))
        out.append(_CODE.format(len(blocks) - 1))
    return "\n".join(out), blocks


def _items(text: str) -> list[tuple[str, str]]:
    """
    (heading, fact-sized text) pairs from markdown-ish text, hard-wrapped lines rejoined.

    Structure is kept where splitting would destroy meaning: a run of short
    list items stays together with the line that introduces it ("The pipeline
    is: find; read; build; …"), and each table row keeps its header row.
    """
    out: list[tuple[str, str]] = []
    heading = ""
    carried = ""   # a lead-in ending in ":" whose list starts in the next block
    for block in re.split(r"\n\s*\n", text):
        entries: list[list[str]] = []   # [kind, text]; kind is "para" or "item"
        if carried:
            entries.append(["para", carried])
            carried = ""
        table_head = ""
        after_table = False

        def flush():
            nonlocal carried
            if len(entries) == 1 and entries[0][0] == "para" and entries[0][1].endswith(":"):
                carried = entries[0][1]
                entries.clear()
                return
            if entries and entries[-1][0] == "para" and entries[-1][1].endswith(":") and len(entries[-1][1]) < 120:
                carried = entries.pop()[1]
            i = 0
            while i < len(entries):
                kind, body = entries[i]
                if kind == "para":
                    j = i + 1
                    items = []
                    while j < len(entries) and entries[j][0] == "item":
                        items.append(entries[j][1])
                        j += 1
                    for f in (_pack_list(body, items) if items else [body]):
                        out.append((heading, f))
                    i = j
                else:
                    j = i
                    items = []
                    while j < len(entries) and entries[j][0] == "item":
                        items.append(entries[j][1])
                        j += 1
                    for f in _pack_list("", items):
                        out.append((heading, f))
                    i = j
            entries.clear()

        for line in block.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            m = _HEADING.match(line)
            if m:
                flush()
                if carried:
                    out.append((heading, carried))
                    carried = ""
                heading = m.group(1).strip()
                continue
            if stripped.startswith("|"):
                cells = [c.strip() for c in stripped.strip("|").split("|")]
                after_table = True
                if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                    continue
                if not table_head:
                    table_head = " | ".join(cells)
                else:
                    out.append((heading, f"{table_head} — " + " | ".join(cells)))
                continue
            if _ITEM_START.match(line):
                entries.append(["item", _ITEM_START.sub("", line).strip()])
            elif entries and not after_table:
                entries[-1][1] += " " + stripped      # hard-wrapped continuation
            else:
                entries.append(["para", stripped])
            after_table = False
        flush()
    if carried:
        out.append((heading, carried))
    return [(h, " ".join(t.split())) for h, t in out if t.strip()]


# Clause breaks: after ";" or "," (but not before an enumerator like "(2)"),
# after ")" (but not the ")" of "(2)"), or before a dash.
_CLAUSE = re.compile(r"(?<=[;,])\s+(?!\(?\d{1,2}\))|(?<=\))(?<!\(\d\))\s+|\s+(?=[—–]\s)")


def _hard_cut(text: str, n: int = ATOMIC_CHARS) -> list[str]:
    """Last resort for text with no sentence or clause breaks (a long URL,
    unspaced CJK): cut at the last space before n, or at n."""
    if re.fullmatch(r"(?:https?://|www\.)\S+", text) and len(text) <= 1000:
        return [text]   # a URL is useless in pieces
    out = []
    while len(text) > n:
        cut = text.rfind(" ", n // 2, n)
        cut = cut if cut > 0 else n
        out.append(text[:cut].strip())
        text = text[cut:].strip()
    if text:
        out.append(text)
    return out


def _pieces(text: str) -> list[str]:
    """Sentences, with any sentence still too long broken at clause boundaries."""
    out: list[str] = []
    for sentence in _SENTENCE_END.split(text):
        if not sentence:
            continue
        if len(sentence) <= ATOMIC_CHARS:
            out.append(sentence)
            continue
        for clause in _CLAUSE.split(sentence):
            out.extend(_hard_cut(clause) if len(clause) > 2 * ATOMIC_CHARS else [clause])
    return out


def _pack(text: str) -> list[str]:
    if len(text) <= ATOMIC_CHARS:
        return [text]
    facts: list[str] = []
    buf = ""
    for piece in _pieces(text):
        piece = piece.strip()
        if not piece:
            continue
        sep = "" if re.search(r"[。！？；]$", buf) else " "
        if buf and len(buf) + 1 + len(piece) > ATOMIC_CHARS:
            facts.append(buf)
            buf = piece
        else:
            buf = f"{buf}{sep}{piece}".strip()
    if buf:
        facts.append(buf)
    return facts


def _subject(text: str) -> str:
    """The thing a paragraph is about, when it opens by naming it:
    "ElwinRansom — local AI companion…", "Pellucid: finance dashboard…"."""
    m = _SUBJECT.match(text.strip())
    if not m:
        return ""
    subj = m.group(1).strip(" *")
    return subj if 2 <= len(subj) <= 40 and subj.lower() not in _STOPWORDS else ""


def _split_facts(content: str) -> list[str]:
    """
    Split content into small standalone facts.  Short content is kept whole.

    Longer content is split into its list items / paragraphs and then
    sentences.  Each fact carries its subject once it stands alone: the
    markdown heading above it, or else the name the text opens with
    ("ElwinRansom — Models: …").  YAML frontmatter is dropped, fenced code
    stays in one piece, and fragments too short to mean anything on their own
    ("It went fine.") stay with the fact before them.
    """
    text = _FRONTMATTER.sub("", content.strip(), count=1).strip()
    if not text:
        return []
    if len(text) <= ATOMIC_CHARS and "\n" not in text:
        return [text]
    text, code = _protect_code(text)

    def restore(t: str) -> str:
        return re.sub("\x00CODE(\\d+)\x00", lambda m: code[int(m.group(1))], t)

    items = _items(text)
    subject = "" if any(h for h, _ in items) else _subject(items[0][1] if items else "")
    facts: list[str] = []
    last_heading = None
    for heading, item in items:
        label = heading or subject
        chunks = [item] if "\x00CODE" in item else _pack(item)
        for fact in chunks:
            if (
                facts and heading == last_heading and len(fact) < FRAGMENT_CHARS
                and " | " not in fact and " | " not in facts[-1]
                and len(facts[-1]) + 1 + len(fact) <= ATOMIC_CHARS + FRAGMENT_CHARS
            ):
                facts[-1] = f"{facts[-1]} {fact}"
                continue
            if label and label.lower() not in fact.lower():
                fact = f"{_clip(label, 60)} — {fact}"
            facts.append(fact)
            last_heading = heading
    facts = [restore(f) for f in facts]
    return facts or [" ".join(restore(text).split())]


def _terms(text: str) -> set[str]:
    return {
        w.lower().replace(",", "") for w in re.findall(r"[A-Za-z0-9$][\w$%-]*(?:[.,]\d+)*", text)
        if w.lower() not in _STOPWORDS
    }


_NEGATIONS = {"not", "no", "never", "cannot", "can't", "isn't", "doesn't", "don't",
              "didn't", "won't", "stopped", "longer", "ceased", "retired", "dropped"}
def _negated(text: str) -> bool:
    return bool(set(re.findall(r"[a-z']+", text.lower())) & _NEGATIONS)


def _value_changed(a: str, b: str) -> bool:
    """Same wording, different value: a number, a date or the polarity changed."""
    return value_changed(a, b) or _negated(a) != _negated(b)


_SESSIONS = {NodeType.SESSION, NodeType.SESSION_SUMMARY}
_EPISODIC = _SESSIONS | {NodeType.EVENT}


def _find_duplicate(content: str, node_type: NodeType, graph: Graph, extra_ids=()):
    """
    (duplicate, corrected) for a new fact — at most one is set.

    duplicate: an active node of the same type that says the same thing.
    corrected: an active node worded (nearly) the same whose number, date or
    polarity differs — the new fact is a correction of it.  Pieces of the
    same write (``extra_ids``) and events are never treated as corrections:
    rows of one table differ by a number on purpose, and "run 17" does not
    correct "run 16".  A short fact whose value changed shares too few terms
    to look like the old one, so ``values.corrects`` compares those by shape.

    Searches the saved FTS index plus ``extra_ids`` (nodes added this call,
    which are not indexed until the graph is saved).
    """
    mine = _terms(content)
    if not mine:
        return None, None
    query = _key_terms(content)
    candidates = list(extra_ids)
    if query:
        candidates += store.search_fts(" OR ".join(query.split()), graph.path, limit=10, active_only=True)
    same_write = set(extra_ids)
    corrected = None
    for cid in dict.fromkeys(candidates):
        node = graph.get_node(cid)
        if node is None or node.zone != "active" or node.type != node_type:
            continue
        theirs = _terms(node.content)
        if corrected is None and cid not in same_write and node_type not in _SESSIONS and corrects(
            content, node.content, event=node_type == NodeType.EVENT
        ):
            corrected = node
            continue
        if not theirs or len(mine & theirs) / len(mine | theirs) < DUPLICATE_JACCARD:
            continue
        if not _value_changed(content, node.content):
            return node, None
        if corrected is None and cid not in same_write and node_type not in _EPISODIC:
            corrected = node
    return None, corrected


def lookalikes(node_ids: list[str], graph: Graph) -> dict[str, str]:
    """
    New facts that differ from an active one mainly in a value, but were not
    clear enough to replace it: {new id: existing id}.  "Uses port 8080" and
    "uses port 9090" may be a change or two ports; whoever wrote it knows.
    """
    found: dict[str, str] = {}
    for nid in node_ids:
        new = graph.get_node(nid)
        if new is None or new.type in _EPISODIC:
            continue
        mine, best = _terms(new.content), 0.0
        query = _key_terms(new.content)
        for cid in store.search_fts(" OR ".join(query.split()), graph.path, limit=10, active_only=True) if query else []:
            old = graph.get_node(cid)
            if old is None or cid in node_ids or old.zone != "active" or old.type != new.type:
                continue
            theirs = _terms(old.content)
            if not value_changed(new.content, old.content):
                continue
            alike = len(mine & theirs) / max(1, len(mine | theirs))
            if alike >= 0.6 and alike > best:
                found[nid], best = cid, alike
    return found


def lookalike_hint(node_ids: list[str], graph: Graph, tool: str) -> str:
    """What to tell the caller about them, or ''."""
    return "".join(
        f"\nCheck: #{old} says \"{_clip(graph.get_node(old).content, 120)}\". If #{new} replaces it, call {tool}(\"{old}\", corrected text)."
        for new, old in lookalikes(node_ids, graph).items()
    )


def _reinforce(node) -> None:
    node.activation_count += 1
    node.last_activated = now_iso()


def _supersede(old, new, graph: Graph) -> None:
    old.zone = ZONE_ARCHIVED
    old.superseded_at = now_iso()
    graph.add_edge(new.id, old.id, EdgeType.SUPERSEDES, weight=0.9)
    if old.is_core:
        new.is_core = True
        old.is_core = False


def observe(
    content: str,
    node_type: NodeType,
    graph: Graph,
    tags: list[str] | None = None,
    auto_link: bool = True,
) -> str:
    """
    Store a memory and return its node id.

    Long content is split into sentence-sized facts (each its own node, linked
    to the others), and a fact we already hold is reinforced instead of being
    stored twice.  When content is split, the id of the first fact is returned;
    ``observe_many`` returns them all.
    """
    ids = observe_many(content, node_type, graph, tags=tags, auto_link=auto_link)
    return ids[0] if ids else ""


def observe_many(
    content: str,
    node_type: NodeType,
    graph: Graph,
    tags: list[str] | None = None,
    auto_link: bool = True,
    report: dict | None = None,
) -> list[str]:
    """
    Like ``observe`` but returns the id of every fact stored or reinforced.

    A fact worded like one we hold but with a different number, date or
    polarity is stored as a correction: it supersedes the old fact, which is
    archived.  Pass ``report={}`` to learn what happened — it is filled with
    ``reinforced`` (ids that already existed) and ``replaced`` ({new: old}).
    """
    ids: list[str] = []
    reinforced: list[str] = []
    replaced: dict[str, str] = {}
    # Split before sanitizing: sanitize caps a node at MAX_NODE_CONTENT_LEN, which
    # used to silently drop everything past the first ~1,000 characters of a write.
    for raw in _split_facts(content):
        fact, flagged, reason = sanitize_node_content(raw)
        if not fact.strip():
            continue
        all_tags = list(tags or [])
        if flagged:
            all_tags.append("flagged")
            if reason:
                all_tags.append(f"flag_reason:{reason[:64]}")
        existing, corrected = _find_duplicate(fact, node_type, graph, extra_ids=ids)
        if existing is not None:
            _reinforce(existing)
            ids.append(existing.id)
            reinforced.append(existing.id)
            continue
        node = graph.add_node(type=node_type, content=fact, tags=all_tags)
        if corrected is not None:
            _supersede(corrected, node, graph)
            replaced[node.id] = corrected.id
        if auto_link:
            _auto_link(node.id, fact, graph)
        ids.append(node.id)
    # Star, not chain: every piece links to the first fact, which usually names
    # the subject, so activation reaches all of them in one hop.
    anchor = ids[0] if ids else None
    for nid in dict.fromkeys(ids[1:]):
        if nid != anchor and nid not in reinforced:
            graph.add_edge(nid, anchor, EdgeType.PART_OF, weight=0.7)
    if report is not None:
        report["reinforced"] = reinforced
        report["replaced"] = replaced
    return ids


_TIDY_SKIP = {NodeType.SESSION, NodeType.SESSION_SUMMARY}


def tidy(graph: Graph, apply: bool = False) -> dict:
    """
    Re-split memories written before facts were kept small.

    Each active node longer than ATOMIC_CHARS is split the way ``observe``
    now splits new writes, subject carried onto every piece.  The node keeps
    its id, edges and salience and becomes the first fact; the rest become new
    nodes linked to it by PART_OF and tagged ``metadata["tidy_of"]`` so
    ``untidy`` can rejoin them.  No hidden copy of the original text is kept:
    a copy erasure cannot see is a copy erasure cannot delete.  Session nodes
    and text that was already truncated ("…") are left alone.  Dry run unless
    ``apply`` is True.
    """
    plan = []
    for node in graph.all_nodes():
        if node.type in _TIDY_SKIP or len(node.content) <= ATOMIC_CHARS + 40:
            continue
        if node.content.rstrip().endswith("…") or "truncated" in node.tags:
            continue
        pieces = _split_facts(node.content)
        if len(pieces) > 1:
            plan.append((node, pieces))
    stats = {"nodes_split": len(plan), "facts_created": sum(len(p) - 1 for _, p in plan), "applied": apply}
    if not apply:
        stats["examples"] = [(n.id, len(n.content), len(p)) for n, p in plan[:10]]
        return stats
    for node, pieces in plan:
        flat = " ".join(node.content.split())
        node.content = pieces[0]
        for seq, piece in enumerate(pieces[1:], 1):
            new = graph.add_node(type=node.type, content=piece, tags=list(node.tags))
            new.created_at = node.created_at
            new.metadata["tidy_of"] = node.id
            if node.metadata.get("by"):
                new.metadata["by"] = node.metadata["by"]
            new.metadata["tidy_seq"] = seq
            m = re.match(r"^(.{1,60}) — ", piece)
            if m and piece not in flat:
                new.metadata["tidy_prefix"] = len(m.group(0))   # a subject label tidy added
            graph.add_edge(new.id, node.id, EdgeType.PART_OF, weight=0.7)
    graph._dirty = True
    return stats


def untidy(graph: Graph, apply: bool = False) -> dict:
    """Undo ``tidy``: rejoin each tidied node's pieces into it and delete the pieces."""
    pieces: dict[str, list] = {}
    for node in graph.all_nodes(zone=None):
        anchor = node.metadata.get("tidy_of")
        if anchor:
            pieces.setdefault(anchor, []).append(node)
    stats = {"nodes_rejoined": 0, "pieces_removed": 0, "applied": apply}
    for anchor_id, parts in pieces.items():
        anchor = graph.get_node(anchor_id)
        if anchor is None:
            continue
        stats["nodes_rejoined"] += 1
        stats["pieces_removed"] += len(parts)
        if apply:
            parts.sort(key=lambda n: n.metadata.get("tidy_seq", 0))
            anchor.content = " ".join(
                [anchor.content] + [p.content[p.metadata.get("tidy_prefix", 0):] for p in parts]
            )
            for p in parts:
                graph.remove_node(p.id)
    if apply:
        graph._dirty = True
    return stats


def current_version(node_id: str, graph: Graph):
    """Follow SUPERSEDES edges from a node to the active fact that replaced it."""
    node = graph.get_node(node_id.strip().lstrip("#"))
    seen: set[str] = set()
    while node is not None and node.zone != "active" and node.id not in seen:
        seen.add(node.id)
        newer = [
            e.source_id for e in graph.edges_for_node(node.id)
            if e.type == EdgeType.SUPERSEDES and e.target_id == node.id
        ]
        if not newer:
            break
        node = graph.get_node(newer[0])
    return node


def update(node_id: str, new_content: str, graph: Graph) -> str:
    """
    Replace a memory with a corrected version.  The new fact supersedes the
    old one, which is archived with a timestamp, so queries show the current
    value with "replaces: ..." and the history stays inspectable.

    An id that was already superseded is followed to its current version, so
    two updates of the same old id cannot fork history.  Long corrections are
    split like any other write.  Returns the id of the new (first) fact.
    Raises KeyError for an unknown id and ValueError for empty content or a
    memory that is no longer active and has no current version.
    """
    nid = node_id.strip().lstrip("#")
    if graph.get_node(nid) is None:
        raise KeyError(f"no memory with id {nid}")
    if not (new_content or "").strip():
        raise ValueError("new content is empty")
    old = current_version(nid, graph)
    if old is None or old.zone != "active":
        raise ValueError(f"memory #{nid} is {graph.get_node(nid).zone} and has no current version to update")
    pieces = _split_facts(new_content) or [new_content.strip()]
    if len(pieces) == 1 and " ".join(pieces[0].split()) == " ".join(old.content.split()):
        return old.id
    if len(pieces) == 1:
        # The corrected text may already be here as a fact of its own. Then that one takes over.
        said = " ".join(pieces[0].split()).lower()
        for node in graph.all_nodes():
            if node.id != old.id and node.type == old.type and " ".join(node.content.split()).lower() == said:
                _supersede(old, node, graph)
                return node.id
    tags = [t for t in old.tags if t != "flagged" and not t.startswith("flag_reason:")]
    new_ids = []
    for piece in pieces:
        clean, flagged, reason = sanitize_node_content(piece)
        ptags = list(tags)
        if flagged:
            ptags.append("flagged")
            if reason:
                ptags.append(f"flag_reason:{reason[:64]}")
        new_ids.append(graph.add_node(type=old.type, content=clean, tags=ptags).id)
    new = graph.get_node(new_ids[0])
    for edge in list(graph.edges_for_node(old.id)):
        if edge.type in (EdgeType.SUPERSEDES, EdgeType.CO_OCCURS):
            continue
        other = edge.target_id if edge.source_id == old.id else edge.source_id
        if edge.source_id == old.id:
            graph.add_edge(new.id, other, edge.type, weight=edge.weight)
        else:
            graph.add_edge(other, new.id, edge.type, weight=edge.weight)
    _supersede(old, new, graph)
    for pid in new_ids[1:]:
        graph.add_edge(pid, new.id, EdgeType.PART_OF, weight=0.7)
    for pid in new_ids:
        _auto_link(pid, graph.get_node(pid).content, graph)
    return new.id


def link(
    source_id: str,
    target_id: str,
    edge_type: EdgeType,
    graph: Graph,
    weight: float = 0.8,
) -> None:
    """Create a typed edge between two nodes."""
    graph.add_edge(source_id, target_id, edge_type, weight=weight)


def write_turn(
    content: str,
    graph: Graph,
    role: str = "user",
    session_id: str | None = None,
) -> str:
    """
    Log a raw conversation turn to the episodic observation store.
    Returns the observation ID.
    """
    obs_id = new_id()
    store.write_observation(
        obs_id=obs_id,
        content=content,
        path=graph.path,
        session_id=session_id,
        role=role,
    )
    return obs_id


def end_session(graph: Graph) -> dict:
    """Run consolidation at the end of a session."""
    return consolidation.run(graph)
