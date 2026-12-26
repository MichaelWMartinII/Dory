from __future__ import annotations

"""
Reflector — conflict resolution, deduplication, and observation compression.

Runs periodically (end of session, or on a schedule) to:

  1. Near-duplicate detection
     Find pairs of nodes with high content similarity.
     Merge them: keep higher-salience node, archive the other.

  2. Supersession (bi-temporal provenance)
     When a newer node clearly supersedes an older one about the same subject,
     add a SUPERSEDES edge and archive the old node.
     The old node is NEVER deleted — it's queryable with zone=None.
     This enables "what was true in the past" queries.

  3. Observation compression (optional, requires LLM)
     Batch old raw observations into compressed_obs entries.
     Falls back gracefully if no LLM is available.

Usage:
    from recordamur.pipeline.reflector import Reflector

    r = Reflector(graph, db_path)
    stats = r.run()
    print(stats)
"""

import re
from pathlib import Path
from typing import Any

from ..graph import Graph
from ..schema import Node, NodeType, EdgeType, ZONE_ACTIVE, ZONE_ARCHIVED, now_iso, new_id
from .. import store
from ..values import corrects, value_changed

_PREF_STOPWORDS = frozenset({
    # Articles / pronouns / conjunctions
    "the", "a", "an", "is", "are", "was", "were", "be", "been", "have", "has",
    "had", "do", "does", "did", "will", "would", "should", "may", "might",
    "can", "could", "to", "of", "in", "on", "at", "for", "with", "by", "from",
    "as", "and", "or", "but", "not", "this", "that", "it", "its", "also",
    "more", "than", "just", "very", "all", "any", "one", "two", "get", "user",
    "users", "i", "my", "me", "their", "they", "them", "when", "where", "what",
    # Preference verbs (the synthesis is about the subject, not the verb)
    "prefers", "prefer", "likes", "like", "enjoys", "enjoy", "avoids", "avoid",
    "wants", "want", "needs", "need", "uses", "use", "used", "using",
    # Generic modifiers that appear across many preferences without being subjects
    "better", "best", "good", "great", "faster", "fast", "slow", "high", "low",
    "strong", "weak", "easy", "hard", "simple", "complex", "over", "instead",
    "rather", "makes", "make", "allows", "allow", "works", "work", "runs", "run",
    # Common action words
    "add", "adds", "added", "new", "build", "built", "write", "written",
    "switch", "switched", "move", "moved", "keep", "kept", "stay", "stick",
})


# ---------------------------------------------------------------------------
# Similarity helpers
# ---------------------------------------------------------------------------

_STOP = {"the", "a", "an", "is", "are", "was", "were", "has", "have",
         "had", "of", "in", "on", "at", "to", "for", "with", "and", "or",
         "it", "its", "as", "by", "that", "this", "any", "more", "be"}

# Words that flip a statement's polarity. "X uses Y" and "X no longer uses Y"
# are lexically near-identical but mean opposite things, so similarity alone
# cannot tell a restatement from a contradiction.
_NEGATIONS = {"not", "no", "never", "cannot", "isn't", "doesn't", "don't",
              "didn't", "won't", "stopped", "longer", "ceased"}


def _word_set(text: str) -> set[str]:
    return set(text.lower().split())


def _significant_words(text: str) -> set[str]:
    """Content words, stripped of punctuation and stopwords."""
    out = set()
    for w in text.lower().split():
        w = w.strip(".,;:!?()[]\"'")
        if w and w not in _STOP and len(w) > 2:
            out.add(w)
    return out


def _jaccard(a: str, b: str) -> float:
    wa, wb = _word_set(a), _word_set(b)
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / len(wa | wb)


# Below this many content words a text carries too little signal to compare by
# overlap: a one-word node like "SQLite" is wholly contained in any paragraph
# that happens to mention SQLite, which would score a perfect 1.0 and archive
# every short concept node in the graph.
_MIN_SIGNIFICANT = 4


def _containment(a: str, b: str) -> float:
    """Overlap relative to the *shorter* text.

    Jaccard divides by the union, so a long, careful correction can never
    score highly against the terse fact it corrects — the more thoroughly the
    correction is written, the more invisible it becomes. Containment does not
    punish that length gap, but it is only meaningful when both sides carry
    enough words to be about something.
    """
    wa, wb = _significant_words(a), _significant_words(b)
    if not wa or not wb:
        return 0.0
    if min(len(wa), len(wb)) < _MIN_SIGNIFICANT:
        return 0.0
    return len(wa & wb) / min(len(wa), len(wb))


def _shared_subject(a: str, b: str) -> bool:
    """Do these two statements appear to be about the same thing?

    Previously this compared the first two significant words, which broke on
    exactly the corrections that matter: a rename changes the opening word
    ("Engram is…" / "Dory is…") and a negation inserts one ("Elwin uses…" /
    "Elwin does not use…"). Overlap anywhere in the content words survives both.
    """
    sa, sb = _significant_words(a), _significant_words(b)
    if not sa or not sb:
        return False
    # With only a word or two to go on, overlap proves nothing — demand the
    # content words match outright rather than merely co-occur.
    if min(len(sa), len(sb)) < _MIN_SIGNIFICANT:
        return sa == sb
    return len(sa & sb) / min(len(sa), len(sb)) >= 0.4


def _polarity_differs(a: str, b: str) -> bool:
    """True when exactly one of the two statements is negated."""
    return bool(_word_set(a) & _NEGATIONS) != bool(_word_set(b) & _NEGATIONS)


def _is_substitution(a: str, b: str) -> bool:
    """True when each text carries a content word the other lacks.

    Distinguishes a replaced value ("called Engram" / "called Dory") from a
    pure elaboration ("Python for projects" / "Python for all projects").
    Only the former risks destroying a fact by merging.
    """
    sa, sb = _significant_words(a), _significant_words(b)
    return bool(sa - sb) and bool(sb - sa)


def _is_contradiction(a: str, b: str) -> bool:
    """A pair that must never be merged: one replaces or negates the other."""
    return _polarity_differs(a, b) or _is_substitution(a, b) or value_changed(a, b)


# "v0.7.0: Haiku extract…" / "v0.8-MCP: Sonnet extract…" or
# "Best local coding: …" / "Best local reasoning: …" — a leading label names
# the subject, and two different labels are two different subjects.
_LABEL = re.compile(r"^\s*\**([^:\n]{1,40}?)\**:\s")
# "Heading — fact": the prefix observe() carries onto split facts.
_PREFIX = re.compile(r"^([^—\n]{1,60}) — ")


def _strip_shared_prefix(a: str, b: str) -> tuple[str, str]:
    """Drop a "Heading — " prefix both texts share; it says where a fact was
    filed, not what it says, and would make every sibling look alike."""
    ma, mb = _PREFIX.match(a), _PREFIX.match(b)
    if ma and mb and ma.group(1).strip().lower() == mb.group(1).strip().lower():
        return a[ma.end():], b[mb.end():]
    return a, b


def _labels_differ(a: str, b: str) -> bool:
    la, lb = _LABEL.match(a), _LABEL.match(b)
    return bool(la and lb and la.group(1).strip().lower() != lb.group(1).strip().lower())


def _only_numbers_differ(a: str, b: str) -> bool:
    """Every word one text has and the other lacks is a number."""
    sa, sb = _significant_words(a), _significant_words(b)
    diff = (sa - sb) | (sb - sa)
    return bool(diff) and all(re.fullmatch(r"[$#v~]?[\d.,%]+[a-z]{0,2}", w) for w in diff)


def _write_groups(graph: Graph) -> dict[str, str]:
    """node id → the id of the write it was split from (via PART_OF)."""
    groups: dict[str, str] = {}
    for edge in graph.all_edges():
        if edge.type == EdgeType.PART_OF:
            groups[edge.source_id] = edge.target_id
            groups.setdefault(edge.target_id, edge.target_id)
    return groups


# ---------------------------------------------------------------------------
# Reflector
# ---------------------------------------------------------------------------

_SESSIONS = {NodeType.SESSION, NodeType.SESSION_SUMMARY}
_EPISODIC = _SESSIONS | {NodeType.EVENT}


def likely_conflict(a: Node, b: Node, groups: dict[str, str] | None = None,
                    min_sim: float = 0.45, min_containment: float = 0.7) -> bool:
    """Do two active facts look like competing values for the same thing?

    Used at query time to flag the older of two conflicting facts before
    consolidation has had a chance to supersede it.
    """
    if a.type != b.type:
        return False
    groups = groups or {}
    ga, gb = groups.get(a.id, a.id), groups.get(b.id, b.id)
    if ga == gb:
        return False
    ta, tb = _strip_shared_prefix(a.content, b.content)
    if _labels_differ(ta, tb) or not _shared_subject(ta, tb):
        return False
    polarity = _polarity_differs(ta, tb)
    if a.type in _EPISODIC and not polarity:
        return False
    if not (polarity or _is_substitution(ta, tb)):
        return False
    return _jaccard(ta, tb) >= min_sim or _containment(ta, tb) >= min_containment


class Reflector:
    """
    Parameters
    ----------
    graph : Graph
    db_path : Path | None
    dup_threshold : float
        Jaccard similarity above which two nodes are considered near-duplicates.
        Default 0.82 (high precision, avoids merging distinct but related nodes).
    supersede_threshold : float
        Jaccard similarity above which two nodes are checked for supersession.
        Lower than dup_threshold — overlapping subject, different content.
        Default 0.45.
    containment_threshold : float
        Overlap relative to the shorter text, above which a contradicting pair
        supersedes even when Jaccard is low. This is the path for a long,
        detailed correction of a terse fact, which Jaccard scores near zero
        purely because of the length gap. Default 0.7 — lower values start
        matching unrelated facts that share generic technical words.
    compress_older_than_hours : float
        Compress raw observations older than this many hours. Default 2.0.
    llm_model : str
        Ollama model for compression. Default "qwen3:14b".
    llm_backend : str
        "ollama" or "openai". Default "ollama".
    llm_base_url : str
        Base URL for OpenAI-compat backend.
    """

    def __init__(
        self,
        graph: Graph,
        db_path: Path | None = None,
        dup_threshold: float = 0.82,
        supersede_threshold: float = 0.45,
        containment_threshold: float = 0.7,
        compress_older_than_hours: float = 2.0,
        llm_model: str = "qwen3:14b",
        llm_backend: str = "ollama",
        llm_base_url: str = "http://localhost:8000",
    ):
        self.graph = graph
        self.db_path = db_path or graph.path
        self.dup_threshold = dup_threshold
        self.supersede_threshold = supersede_threshold
        self.containment_threshold = containment_threshold
        self.compress_older_than_hours = compress_older_than_hours
        self.llm_model = llm_model
        self.llm_backend = llm_backend
        self.llm_base_url = llm_base_url

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------

    def run(self) -> dict:
        stats: dict = {
            "duplicates_merged": 0,
            "supersessions_applied": 0,
            "observations_compressed": 0,
            "behavioral_preferences_synthesized": 0,
            "errors": 0,
            "error_details": [],
        }

        try:
            stats["duplicates_merged"] = self._merge_duplicates()
        except Exception as e:
            stats["errors"] += 1
            stats["error_details"].append(f"merge_duplicates: {e}")

        try:
            stats["supersessions_applied"] = self._apply_supersessions()
        except Exception as e:
            stats["errors"] += 1
            stats["error_details"].append(f"apply_supersessions: {e}")

        try:
            stats["observations_compressed"] = self._compress_observations()
        except Exception as e:
            stats["errors"] += 1
            stats["error_details"].append(f"compress_observations: {e}")

        try:
            stats["behavioral_preferences_synthesized"] = self._synthesize_behavioral_preferences()
        except Exception as e:
            stats["errors"] += 1
            stats["error_details"].append(f"synthesize_behavioral_preferences: {e}")

        self.graph._recompute_salience()
        self.graph.save()
        return stats

    def find_near_duplicates(self) -> list[tuple[Node, Node, float]]:
        """
        Return pairs of nodes with Jaccard similarity >= dup_threshold.
        Compares across all zones so archived duplicates are caught too.
        Each pair is (node_a, node_b, similarity), a before b by ID sort.
        """
        nodes = self.graph.all_nodes(zone=None)  # all zones — archived dupes must be caught
        pairs: list[tuple[Node, Node, float]] = []
        for i, a in enumerate(nodes):
            for b in nodes[i + 1:]:
                if a.type != b.type:
                    continue  # only compare same-type nodes
                sim = _jaccard(a.content, b.content)
                if sim >= self.dup_threshold:
                    pairs.append((a, b, sim))
        return pairs

    def find_supersession_candidates(self) -> list[tuple[Node, Node]]:
        """
        Return (old_node, new_node) pairs where the newer node likely
        supersedes the older one about the same subject.

        Criteria:
          - Same type
          - Jaccard in [supersede_threshold, dup_threshold)  (similar but not duplicate)
          - Shared subject words
          - new_node created_at > old_node created_at
        """
        nodes = sorted(
            self.graph.all_nodes(zone=ZONE_ACTIVE),
            key=lambda n: n.created_at,
        )
        groups = _write_groups(self.graph)
        candidates: list[tuple[Node, Node]] = []
        for i, a in enumerate(nodes):
            for b in nodes[i + 1:]:
                if a.type != b.type:
                    continue
                # Pieces of one write are siblings — a table's rows, a list's
                # items — never corrections of each other.
                ga, gb = groups.get(a.id), groups.get(b.id)
                if ga is not None and ga == gb:
                    continue
                ta, tb = _strip_shared_prefix(a.content, b.content)
                if _labels_differ(ta, tb):
                    continue
                if a.type not in _SESSIONS and corrects(tb, ta, event=a.type == NodeType.EVENT):
                    candidates.append((a, b))
                    continue
                if not _shared_subject(ta, tb):
                    continue

                sim = _jaccard(ta, tb)
                polarity = _polarity_differs(ta, tb)
                contradicts = polarity or _is_substitution(ta, tb)

                # Events are things that happened; "run 17" does not correct
                # "run 16". Only an explicit negation retires an event.
                if a.type in _EPISODIC and not polarity:
                    continue

                # A contradiction supersedes at any similarity above the floor,
                # including above dup_threshold — that band is where a rename
                # would otherwise be merged and one side destroyed.
                if contradicts and sim >= self.supersede_threshold:
                    candidates.append((a, b))
                    continue

                # Same-polarity restatement: the original band.
                if self.supersede_threshold <= sim < self.dup_threshold:
                    candidates.append((a, b))
                    continue

                # A detailed correction of a terse fact scores near zero on
                # Jaccard purely because of the length gap; containment sees it.
                if (contradicts
                        and _containment(ta, tb) >= self.containment_threshold):
                    candidates.append((a, b))

        return candidates

    # ------------------------------------------------------------------
    # Internal — deduplication
    # ------------------------------------------------------------------

    def _merge_duplicates(self) -> int:
        pairs = self.find_near_duplicates()
        merged = 0
        archived_ids: set[str] = set()

        for a, b, sim in pairs:
            if a.id in archived_ids or b.id in archived_ids:
                continue

            # Never merge a pair where one replaces or negates the other.
            # Merging hard-deletes the loser and picks by salience, so an
            # entrenched wrong fact would beat the correction that fixes it.
            # Leave these for _apply_supersessions, which archives by recency.
            if _is_contradiction(a.content, b.content):
                continue

            # Keep the higher-salience node; archive the other
            keep, drop = (a, b) if a.salience >= b.salience else (b, a)

            # Transfer activation count and provenance to winner. Erasure
            # finds raw turns through source_obs_ids; dropping them here
            # would leave the loser's source text behind after a forget.
            for key in ("source_obs_ids", "sessions_seen"):
                merged_vals = sorted(set(keep.metadata.get(key) or []) | set(drop.metadata.get(key) or []))
                if merged_vals:
                    keep.metadata[key] = merged_vals
            names = [drop.metadata.get("by"), *drop.metadata.get("also", [])]
            also = [*keep.metadata.get("also", [])]
            also += [n for n in dict.fromkeys(names) if n and n != keep.metadata.get("by") and n not in also]
            if also:
                keep.metadata["also"] = also
            if keep.metadata.get("sessions_seen"):
                keep.distinct_sessions = len(keep.metadata["sessions_seen"])
            keep.activation_count += drop.activation_count
            keep.last_activated = max(keep.last_activated, drop.last_activated)

            # Rewire any edges pointing to drop → point to keep
            self.graph.move_edges(drop.id, keep.id)

            # Hard-delete the duplicate node (rewiring already handled above)
            self.graph.remove_node(drop.id, remove_incident_edges=False)
            archived_ids.add(drop.id)
            merged += 1

        return merged

    # ------------------------------------------------------------------
    # Internal — supersession
    # ------------------------------------------------------------------

    def _apply_supersessions(self) -> int:
        candidates = self.find_supersession_candidates()
        applied = 0
        archived_ids: set[str] = set()

        for old, new in candidates:
            if old.id in archived_ids or new.id in archived_ids:
                continue

            # Archive the old node with bi-temporal timestamp
            old.zone = ZONE_ARCHIVED
            old.superseded_at = now_iso()
            archived_ids.add(old.id)

            # Add provenance edge: new --[SUPERSEDES]--> old
            self.graph.add_edge(new.id, old.id, EdgeType.SUPERSEDES, weight=0.9)
            applied += 1

        return applied

    # ------------------------------------------------------------------
    # Internal — behavioral preference synthesis
    # ------------------------------------------------------------------

    def _synthesize_behavioral_preferences(self) -> int:
        """
        Disabled: keyword-frequency synthesis generates low-quality noise nodes
        ("User shows repeated preference for 'X'") that pollute query results.
        Signal strength is now handled structurally via confidence-seeded
        activation_count and distinct_sessions weighting in salience.

        Returns 0 without touching the graph.
        """
        return 0

    def _synthesize_behavioral_preferences_disabled(self) -> int:
        """
        Original implementation — kept for reference.

        Detect latent preferences reinforced by repeated explicit preference statements
        across sessions.

        Algorithm:
          1. Extract only PREFERENCE nodes (not CONCEPT — concept mentions are topic
             engagement, not stated preferences, and produce keyword noise).
          2. For each node, compute subject keywords (content minus stopwords).
          3. Build an inverted index: keyword → list of PREFERENCE nodes.
          4. For any keyword appearing in 4+ PREFERENCE nodes spanning at least
             3 distinct calendar days, synthesize a meta-preference node.
          5. Do NOT auto-promote to is_core — let normal salience promotion handle it.
          6. Skip already-synthesized keywords (deduplicated across Reflector runs).

        No LLM calls — pure graph aggregation.
        """
        from collections import defaultdict

        # PREFERENCE-only: CONCEPT nodes generate topic noise, not preference signal
        nodes = [n for n in self.graph.all_nodes(zone=ZONE_ACTIVE) if n.type == NodeType.PREFERENCE]

        if len(nodes) < 4:
            return 0

        # Build inverted index: subject_keyword → [PREFERENCE node, ...]
        keyword_index: dict[str, list[Node]] = defaultdict(list)
        for node in nodes:
            # Skip already-synthesized nodes as sources to avoid compounding artifacts
            if "synthesized" in (node.tags or []):
                continue
            words = {
                w for w in node.content.lower().split()
                if len(w) >= 4 and w not in _PREF_STOPWORDS
            }
            for word in words:
                keyword_index[word].append(node)

        # Collect already-synthesized keywords to avoid duplicates
        existing_synthetic = set()
        for node in self.graph.all_nodes(zone=ZONE_ACTIVE):
            if node.metadata.get("synthesized_from_keyword"):
                existing_synthetic.add(node.metadata["synthesized_from_keyword"])

        synthesized = 0
        for keyword, cluster in keyword_index.items():
            # Require 4+ source preferences (up from 3) to reduce false positives
            if len(cluster) < 4:
                continue
            if keyword in existing_synthetic:
                continue

            # Require 3+ distinct dates (up from 2) — must span multiple sessions
            dates = {n.created_at[:10] for n in cluster if n.created_at}
            if len(dates) < 3:
                continue

            n_sessions = len(dates)
            content = (
                f"User shows repeated preference for '{keyword}' "
                f"(reinforced across {n_sessions} sessions)"
            )

            # Create the synthetic PREFERENCE node — NOT is_core, earn it via salience
            new_node = self.graph.add_node(
                type=NodeType.PREFERENCE,
                content=content,
                tags=["synthesized", keyword],
            )
            new_node.metadata["synthesized_from_keyword"] = keyword
            new_node.metadata["source_node_ids"] = [n.id for n in cluster]

            # Link to source nodes with CO_OCCURS edges
            for src in cluster:
                self.graph.add_edge(new_node.id, src.id, EdgeType.CO_OCCURS, weight=0.7)

            synthesized += 1

        return synthesized

    # ------------------------------------------------------------------
    # Internal — observation compression
    # ------------------------------------------------------------------

    def _compress_observations(self) -> int:
        """
        Compress old uncompressed observations into a summary entry.
        Requires LLM. Falls back to a simple concatenation if unavailable.
        """
        from datetime import timedelta

        cutoff_iso = (
            __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
            - timedelta(hours=self.compress_older_than_hours)
        ).isoformat()

        conn = store._connect(self.db_path)
        rows = conn.execute(
            """SELECT * FROM observations
               WHERE compressed=0 AND created_at < ?
               ORDER BY created_at ASC""",
            (cutoff_iso,),
        ).fetchall()

        if not rows:
            return 0

        raw_obs = [dict(r) for r in rows]
        source_ids = [r["id"] for r in raw_obs]

        turns_text = "\n".join(
            f"{r.get('role','?').upper()}: {r.get('content','')}" for r in raw_obs
        )

        summary = self._summarize(turns_text)
        if not summary:
            return 0

        # Write compressed entry
        comp_id = new_id()
        session_id = raw_obs[0].get("session_id")
        conn.execute(
            """INSERT OR IGNORE INTO compressed_obs
               (id, session_id, content, created_at, source_ids)
               VALUES (?,?,?,?,?)""",
            (comp_id, session_id, summary, now_iso(), str(source_ids)),
        )
        # Mark source observations as compressed
        conn.execute(
            f"UPDATE observations SET compressed=1 WHERE id IN ({','.join('?'*len(source_ids))})",
            source_ids,
        )
        conn.commit()
        return len(source_ids)

    def _summarize(self, turns_text: str) -> str | None:
        """Call LLM to summarize a batch of observations. Returns None on failure."""
        prompt = (
            "Summarize the key facts from these conversation turns in 2-4 bullet points. "
            "Focus on durable facts, decisions, and context — not filler.\n\n"
            + turns_text
        )
        try:
            if self.llm_backend == "ollama":
                import ollama
                resp = ollama.chat(
                    model=self.llm_model,
                    messages=[{"role": "user", "content": prompt}],
                    think=False,
                    options={"temperature": 0.1},
                )
                return resp["message"]["content"].strip()
            elif self.llm_backend == "openai":
                import httpx
                r = httpx.post(
                    f"{self.llm_base_url.rstrip('/')}/v1/chat/completions",
                    json={
                        "model": self.llm_model,
                        "messages": [{"role": "user", "content": prompt}],
                        "temperature": 0.1,
                    },
                    timeout=60,
                )
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"].strip()
        except Exception:
            return None
