from __future__ import annotations

"""
Observer — the extraction engine for Engram's memory pipeline.

Every N conversation turns, Observer calls a local LLM to extract durable
facts from the conversation and writes them into the graph as nodes and edges.
Raw turns are always logged to the episodic observations table first.

Confidence scoring guards against false memory: extractions below the
confidence floor are logged but not written to the graph.

Usage:
    from captaincuttle.pipeline import Observer

    obs = Observer(graph, db_path)
    obs.add_turn("user", "I'm working on AllergyFind today")
    obs.add_turn("assistant", "What do you need help with?")
    obs.flush()  # force extraction at end of session
"""

import concurrent.futures
import logging
import re
import threading
from typing import Any

from ..graph import Graph
from ..schema import NodeType, EdgeType, new_id, now_iso
from .. import store, session as _session
from ..sanitize import sanitize_node_content
from ..values import value_changed
from .llm_util import LLM_TIMEOUT, parse_llm_json, response_text

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Extraction prompt
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = """You are a precise memory extraction system for an AI agent.
Given a conversation, extract only durable, meaningful facts worth remembering long-term.

Return ONLY valid JSON matching this schema exactly:
{
  "nodes": [
    {
      "type": "ENTITY | CONCEPT | EVENT | PREFERENCE | BELIEF | PROCEDURE | WORKING",
      "content": "concise natural language description",
      "tags": ["tag1", "tag2"],
      "confidence": 0.0,
      "supersedes_hint": "optional: if this fact UPDATES or REPLACES a prior value, describe the OLD value here (e.g. 'BBQ sauce was Sweet Baby Ray\\'s', 'pre-approval was $350,000'). Omit if not an update.",
      "start_date": "YYYY-MM-DD or empty — the date this fact began (use when the start matters for 'how long have I...' questions, e.g. job start, subscription start, symptom onset). Omit if not applicable.",
      "amount": "numeric value with unit if present (e.g. '3 times', '$350,000', '5 lbs', '2 hours/week'). Omit if not a quantifiable fact."
    }
  ],
  "edges": [
    {
      "source_content": "exact content of source node",
      "target_content": "exact content of target node",
      "type": "WORKS_ON | INTERESTED_IN | PREFERS | USES | PART_OF | CAUSED | RELATED_TO | INSTANCE_OF",
      "weight": 0.8
    }
  ]
}

Rules:
- ENTITY: a person, place, project, tool, or organization
- CONCEPT: an idea, domain, technology, or pattern
- EVENT: something that happened or was decided. If a session date is provided at the top
  and the event includes relative timing ("yesterday", "last week", "a month ago", "2 weeks
  ago"), calculate and include the approximate absolute date in the content.
  Example: "User bought smoker (approx. 2023-03-10, purchased about a week before session 2023-03-17)"
  Example: "User attended baking class (approx. 2022-03-20, mentioned as yesterday in session 2022-03-21)"
- PREFERENCE: a stated or clearly implied preference or working style. Capture these signals:
  positive ("I like/love/enjoy/prefer"), negative ("I hate/dislike/avoid", "this sucked"),
  commitment ("I'll stick with", "I always use", "I never"), and repeated behavior
  (choosing the same thing multiple times). Do not require explicit "I prefer" language.
  IMPORTANT — also extract PREFERENCE for:
  * Personal lifestyle choices and routines (bedtime habits, dietary choices, exercise patterns)
    even when described procedurally. "User winds down with meditation before 9:30 PM and
    avoids phone use in the evening" is a PREFERENCE, not just a PROCEDURE.
  * Viewing/listening/reading habits: genre, platform, format. "User watches Netflix stand-up
    specials" and "User listens to history podcasts (Hardcore History, Lore)" are PREFERENCES.
  * Dietary and recipe choices: "User makes coffee creamer with almond milk, vanilla, honey"
    reveals a PREFERENCE for natural/homemade creamers — extract that, not just the recipe steps.
  * Avoidances and constraints with conditions: "no phone after 9:30 PM", "avoids crowded venues",
    "prefers under 45-minute workouts". Capture the constraint, not just the general topic.
  When a PROCEDURE also reveals a clear personal preference, extract BOTH nodes.
- BELIEF: an assertion about the world the speaker holds to be true
- PROCEDURE: a repeatable step-by-step process, workflow, skill, or algorithm the user applies
- WORKING: a session-scoped fact relevant NOW but not necessarily a lasting preference or belief.
  Use for: current tasks ("user is currently comparing X vs Y"), temporary states ("user is visiting
  Tokyo this week"), and in-progress decisions ("user is deciding whether to buy a NAS"). These will
  be auto-archived after consolidation if never reinforced again.
- supersedes_hint: use when the conversation explicitly updates or corrects a prior value ("I switched to X", "now it's Y instead of Z", "updated from A to B", "my new X is Y"). Describe the OLD value briefly so it can be found and archived.
- start_date: extract when facts imply a duration ("I've been working at X since March", "started taking medication last Monday", "joined the gym 3 months ago"). Calculate the approximate ISO date using the session date if provided.
- amount: extract quantifiable values so counting questions can read the answer directly. "User went to the gym 3 times this week" → amount: "3 times/week". "User's pre-approval is $400,000" → amount: "$400,000".
- confidence: 0.9+ for explicitly stated facts, 0.7-0.89 for strongly implied, below 0.7 for uncertain
- Only extract facts that would still be useful in a future unrelated session
- Skip pleasantries, filler, and transient task details
- Keep content concise but specific — aim for one clear sentence per node
- Do NOT generalize away specificity. Preserve: genre names, platform names, brand names,
  time constraints, frequency constraints, and qualifying conditions.
  WRONG: "User likes comedy" — RIGHT: "User prefers Netflix stand-up comedy specials with strong storytelling"
  WRONG: "User enjoys podcasts" — RIGHT: "User prefers history podcasts (Hardcore History, Lore, The Dollop) during commute"
  WRONG: "User has bedtime habits" — RIGHT: "User avoids phone use after 9:30 PM as part of wind-down routine"
- Indexed list items: when the assistant provided a numbered list, capture specific
  items by exact position. Do not collapse the category.
  WRONG: "Assistant discussed media production parameters" — RIGHT: "Parameter 27 in assistant's 100-parameter list was 'Sound effects (ambient, diegetic, non-diegetic)'"
- Physical/visual descriptions of named entities: capture these exactly.
  WRONG: "Andy's appearance described" — RIGHT: "In the screenplay, Andy wore an untidy, stained white shirt"
- Precise assistant outputs the user may later quote back: specific moves in a game,
  exact measurements, exact code, song note sequences. Capture verbatim, not summarized.
- Return {"nodes": [], "edges": []} if nothing meaningful to extract"""

_USER_TEMPLATE = """Extract memories from this conversation:

{turns}"""

_USER_TEMPLATE_WITH_DATE = """Session date: {session_date}

Extract memories from this conversation:

{turns}"""


# ---------------------------------------------------------------------------
# Implicit preference inference prompt
# ---------------------------------------------------------------------------

_IMPLICIT_PREF_SYSTEM = """You are inferring IMPLICIT preferences — things someone values or prefers that were NEVER explicitly stated.

Given a list of facts (events, entities, concepts) extracted from a conversation, identify preferences implied by patterns or choices described, even if the person never said "I prefer" or "I like."

Examples of valid inferences:
- Multiple cooking events → "Prefers home cooking over eating out"
- Repeated 5am workout mentions → "Prefers early morning exercise"
- Jazz chosen in two different contexts → "Prefers jazz music"
- Evening meditation described as routine → "Prefers evening wind-down with meditation"

Return ONLY valid JSON:
{
  "inferred_preferences": [
    {
      "content": "concise preference statement (e.g. 'Prefers X over Y' or 'Values X')",
      "confidence": 0.75,
      "basis": "one sentence: what behavior implies this"
    }
  ]
}

Rules:
- Only infer from CLEAR behavioral patterns, NOT single mentions
- Confidence 0.9+ only when the implication is near-certain
- 0.7–0.89 for strong but not certain implications
- Do NOT re-infer preferences that were already explicitly extracted
- Return {"inferred_preferences": []} if nothing clear to infer"""


# ---------------------------------------------------------------------------
# LLM backends
# ---------------------------------------------------------------------------

def _user_message(turns_text: str, session_date: str = "") -> str:
    if session_date:
        return _USER_TEMPLATE_WITH_DATE.format(session_date=session_date, turns=turns_text)
    return _USER_TEMPLATE.format(turns=turns_text)


def _call_ollama(turns_text: str, model: str, session_date: str = "") -> dict | None:
    try:
        import ollama
        resp = ollama.chat(
            model=model,
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": _user_message(turns_text, session_date)},
            ],
            format="json",
            think=False,
            options={"temperature": 0.1},
        )
        return parse_llm_json(resp["message"]["content"]) or {"_error": "JSON parse failed"}
    except Exception as e:
        return {"_error": str(e)}


def _call_openai_compat(turns_text: str, model: str, base_url: str, api_key: str = "local", session_date: str = "") -> dict | None:
    try:
        import httpx
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": _user_message(turns_text, session_date)},
            ],
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
        }
        r = httpx.post(
            f"{base_url.rstrip('/')}/v1/chat/completions",
            json=payload,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=LLM_TIMEOUT,
        )
        r.raise_for_status()
        content = r.json()["choices"][0]["message"]["content"]
        return parse_llm_json(content) or {"_error": "JSON parse failed"}
    except Exception as e:
        return {"_error": str(e)}


def _call_anthropic(turns_text: str, model: str, api_key: str, session_date: str = "") -> dict | None:
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=api_key)
        resp = client.messages.create(
            model=model,
            max_tokens=4096,
            system=_SYSTEM_PROMPT,
            messages=[
                {"role": "user", "content": _user_message(turns_text, session_date)}
            ],
        )
        return parse_llm_json(response_text(resp)) or {"_error": "JSON parse failed"}
    except Exception as e:
        return {"_error": str(e)}


def _extract_numeric_value(text: str) -> float | None:
    """
    Extract the first significant numeric value from text.
    Handles plain integers, decimals, and currency (e.g. $350,000).
    Returns None if no number found.
    """
    matches = re.findall(r"\$?(\d{1,3}(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?)", text)
    for m in matches:
        try:
            return float(m.replace(",", ""))
        except ValueError:
            continue
    return None


def _is_elaboration(old_content: str, new_content: str, overlap_threshold: float = 0.6) -> bool:
    """
    Return True if new_content elaborates on old_content rather than replacing it.

    Heuristic: if a significant fraction of the old content's meaningful words appear
    in the new content, and the new content is longer, it's likely an elaboration
    ("uses FastAPI" → "uses FastAPI with PostgreSQL and asyncpg").

    This is intentionally conservative — false negatives (missing a REFINES) are
    preferable to false positives (wrongly not archiving a true supersession).
    """
    _stop = frozenset({
        "a", "an", "the", "is", "are", "was", "were", "to", "of", "in", "on",
        "at", "for", "with", "by", "and", "or", "not", "it", "its", "i", "my",
    })

    def _words(text: str) -> set[str]:
        return {w.lower() for w in re.findall(r"[a-zA-Z]\w*", text) if w.lower() not in _stop and len(w) >= 3}

    old_words = _words(old_content)
    new_words = _words(new_content)

    if not old_words or len(new_content) <= len(old_content):
        return False

    overlap = len(old_words & new_words) / len(old_words)
    return overlap >= overlap_threshold


# ---------------------------------------------------------------------------
# Low-information turn filter
# ---------------------------------------------------------------------------

_LOW_INFO_EXACT = frozenset({
    "ok", "okay", "k", "kk", "yep", "yup", "yeah", "yes", "no", "nope",
    "sure", "thanks", "thank you", "ty", "thx", "np", "no problem",
    "got it", "got it thanks", "sounds good", "sounds great", "great",
    "perfect", "alright", "cool", "nice", "awesome", "lol", "haha",
    "understood", "noted", "will do", "done", "good", "fine",
})


def _is_low_info(text: str) -> bool:
    """Return True if the turn carries no extractable information."""
    stripped = text.strip().rstrip(".,!?").lower()
    if stripped in _LOW_INFO_EXACT:
        return True
    words = stripped.split()
    # Very short turns with no proper nouns are likely filler
    if len(words) <= 4 and all(w in _LOW_INFO_EXACT for w in words):
        return True
    return False


# ---------------------------------------------------------------------------
# Observer
# ---------------------------------------------------------------------------

class Observer:
    """
    Buffers conversation turns and periodically extracts memories via LLM.

    Parameters
    ----------
    graph : Graph
        The Engram graph to write extracted nodes/edges into.
    db_path : Path
        Path to the captaincuttle.db SQLite file (for observation logging).
    model : str
        Ollama model name or OpenAI-compat model name.
    backend : str
        "ollama" or "openai" (OpenAI-compatible endpoint).
    base_url : str
        Base URL for OpenAI-compat backend (e.g. "http://localhost:8000").
    api_key : str
        API key for OpenAI-compat backend (default "local" for Clanker/llama.cpp).
    threshold : int
        Number of turns to buffer before auto-extracting. Default 5.
    confidence_floor : float
        Minimum confidence to write a node to the graph. Default 0.7.
    session_id : str | None
        ID for this session, used to group observations. Auto-generated if None.
    """

    def __init__(
        self,
        graph: Graph,
        db_path=None,
        model: str = "qwen3:14b",
        backend: str = "ollama",
        base_url: str = "http://localhost:8000",
        api_key: str = "local",
        threshold: int = 5,
        confidence_floor: float = 0.7,
        session_id: str | None = None,
        infer_implicit: bool = False,
    ):
        self.graph = graph
        self.db_path = db_path or graph.path
        self.model = model
        self.backend = backend
        self.base_url = base_url
        self.api_key = api_key
        self.threshold = threshold
        self.confidence_floor = confidence_floor
        self.session_id = session_id or new_id()
        self.infer_implicit = infer_implicit

        self._buffer: list[dict] = []
        self._stats = {"turns_logged": 0, "extractions_run": 0, "nodes_written": 0, "nodes_skipped": 0, "implicit_inferred": 0, "errors": 0}

        # Async extraction: LLM calls run in parallel, writes serialized via _write_lock
        self._executor = concurrent.futures.ThreadPoolExecutor(
            max_workers=2, thread_name_prefix="captaincuttle_obs"
        )
        self._write_lock = threading.Lock()
        self._pending: list[concurrent.futures.Future] = []
        self._pending_lock = threading.Lock()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def add_turn(self, role: str, content: str) -> None:
        """
        Add a conversation turn. Logs it immediately to the episodic store
        and triggers async extraction when the buffer hits the threshold.
        """
        obs_id = new_id()
        store.write_observation(
            obs_id=obs_id,
            content=content,
            path=self.db_path,
            session_id=self.session_id,
            role=role,
            created_at=now_iso(),
        )
        self._stats["turns_logged"] += 1
        if _is_low_info(content):
            return  # log to episodic store but skip extraction buffer
        # obs_id travels with the turn so _write() can stamp provenance onto the
        # nodes extracted from it. Without this link, erasing a node cannot find
        # the raw turn it came from and the text survives the erasure.
        self._buffer.append({"role": role, "content": content, "obs_id": obs_id})

        if len(self._buffer) >= self.threshold:
            # Snapshot and clear the buffer immediately so add_turn() returns fast.
            # The actual LLM call + write happen in the thread pool.
            buffer_snapshot = list(self._buffer)
            self._buffer = []
            future = self._executor.submit(self._run_extract, buffer_snapshot)
            with self._pending_lock:
                self._pending.append(future)

    def flush(self, session_date: str = "") -> dict:
        """
        Force extraction of any remaining buffered turns, wait for all
        in-flight extractions to complete, then save the graph.
        Call at end of session. Returns extraction stats.
        """
        if self._buffer:
            buffer_snapshot = list(self._buffer)
            self._buffer = []
            future = self._executor.submit(self._run_extract, buffer_snapshot, session_date)
            with self._pending_lock:
                self._pending.append(future)

        # Drain all in-flight futures before saving
        with self._pending_lock:
            pending = list(self._pending)
            self._pending.clear()
        for future in pending:
            try:
                future.result(timeout=300)
            except Exception as e:
                self._stats["errors"] += 1
                logger.warning("Extraction worker failed: %s", e)

        self.graph.save()
        return dict(self._stats)

    def close(self) -> None:
        """Shut down the thread pool. Safe to call multiple times."""
        self._executor.shutdown(wait=False)

    def __del__(self) -> None:
        try:
            self._executor.shutdown(wait=False)
        except Exception:
            pass

    def stats(self) -> dict:
        return dict(self._stats)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _run_extract(self, buffer_snapshot: list[dict], session_date: str = "") -> None:
        """Worker: runs in thread pool. LLM call is parallel; write is serialized."""
        turns_text = "\n".join(
            f"{t['role'].upper()}: {t['content']}" for t in buffer_snapshot
        )
        source_obs_ids = [t["obs_id"] for t in buffer_snapshot if t.get("obs_id")]
        self._stats["extractions_run"] += 1

        raw = self._call_llm(turns_text, session_date=session_date)
        if not raw or "_error" in raw:
            self._stats["errors"] += 1
            logger.warning(
                "Extraction failed (%s backend, model %s): %s",
                self.backend, self.model, (raw or {}).get("_error", "no response"),
            )
            return

        with self._write_lock:
            self._write(raw, source_obs_ids=source_obs_ids)
            # Optional second pass: infer implicit preferences from extracted events/concepts
            if self.infer_implicit and raw.get("nodes"):
                implicit = self._infer_implicit_preferences(raw["nodes"])
                if implicit:
                    # Implicit nodes are inferred from the same turns, so they
                    # inherit the same provenance.
                    self._write({"nodes": implicit, "edges": []}, source_obs_ids=source_obs_ids)
                    self._stats["implicit_inferred"] += len(implicit)

    def _call_llm(self, turns_text: str, session_date: str = "") -> dict | None:
        if self.backend == "ollama":
            return _call_ollama(turns_text, self.model, session_date=session_date)
        elif self.backend == "openai":
            return _call_openai_compat(turns_text, self.model, self.base_url, self.api_key, session_date=session_date)
        elif self.backend == "anthropic":
            return _call_anthropic(turns_text, self.model, self.api_key, session_date=session_date)
        return None

    def _write(self, extracted: dict, source_obs_ids: list[str] | None = None) -> None:
        """
        Write extracted nodes and edges into the graph.

        source_obs_ids records which raw observations these nodes were derived
        from. captaincuttle.erasure uses that link to remove the originating turns when a
        node is erased.
        """
        source_obs_ids = source_obs_ids or []
        nodes_data = extracted.get("nodes", [])
        edges_data = extracted.get("edges", [])

        # Build a content→node_id map for edge linking
        content_to_id: dict[str, str] = {n.content: n.id for n in self.graph.all_nodes()}

        for nd in nodes_data:
            confidence = float(nd.get("confidence", 0.0))
            raw_content = (nd.get("content") or "").strip()
            if not raw_content:
                continue

            # Sanitize before confidence check so truncation/flags are always applied
            content, flagged, flag_reason = sanitize_node_content(raw_content)

            if confidence < self.confidence_floor:
                self._stats["nodes_skipped"] += 1
                # Still log it as a low-confidence observation so it's auditable
                store.write_observation(
                    obs_id=new_id(),
                    content=f"[LOW_CONFIDENCE={confidence:.2f}] {content}",
                    path=self.db_path,
                    session_id=self.session_id,
                    role="observer",
                )
                continue

            try:
                node_type = NodeType(nd.get("type", "CONCEPT").upper())
            except ValueError:
                node_type = NodeType.CONCEPT

            tags = [t for t in (nd.get("tags") or []) if isinstance(t, str)]
            if flagged:
                tags.append("flagged")
                if flag_reason:
                    tags.append(f"flag_reason:{flag_reason[:64]}")

            # Avoid duplicating very similar content (simple dedup)
            existing = self._find_similar(content)
            # Same words, new value: a correction, which observe_many handles.
            if existing and not value_changed(existing.content, content):
                self._merge_into(existing, nd, source_obs_ids, reinforce=True)
                content_to_id[content] = existing.id
                self._stats["nodes_written"] += 1
                continue

            # session.observe_many has its own (stricter-normalised) dedup and
            # may split long content, so it can hand back nodes that already
            # existed. Those must be merged into — resetting their provenance
            # as if new would lose the source turns erasure needs to find.
            before = set(self.graph._nodes)
            ids = _session.observe_many(content, node_type, self.graph, tags=tags)
            if not ids:
                continue
            node_id = ids[0]
            content_to_id[content] = node_id
            self._stats["nodes_written"] += 1
            for other_id in dict.fromkeys(ids):
                if other_id in before:
                    other = self.graph.get_node(other_id)
                    if other is not None:
                        self._merge_into(other, nd, source_obs_ids, reinforce=False)
            if node_id in before:
                continue
            fresh_ids = [i for i in dict.fromkeys(ids) if i not in before]

            # Supersession: if the LLM identified this as an update to a prior value,
            # find the old node and create a SUPERSEDES edge + archive it.
            supersedes_hint = (nd.get("supersedes_hint") or "").strip()
            if supersedes_hint and len(supersedes_hint) >= 8:
                old_node = self._find_similar(supersedes_hint, threshold=0.40)
                if old_node and old_node.id not in fresh_ids and old_node.zone == "active":
                    from ..schema import ZONE_ARCHIVED, now_iso as _now_iso
                    old_node.zone = ZONE_ARCHIVED
                    old_node.superseded_at = _now_iso()
                    self.graph.add_edge(node_id, old_node.id, EdgeType.SUPERSEDES, weight=0.95)

            # Seed activation_count from extraction confidence so that weak signals
            # (single mentions, low confidence) start lower and decay faster than
            # strongly-confirmed facts. Prevents one-off questions from persisting
            # with the same salience as repeatedly-confirmed preferences.
            # WORKING nodes are always seeded at 2 — they must clear the salience
            # floor (0.1) immediately since they're relevant by definition in-session,
            # but they decay faster than reinforced nodes if never seen again.
            for node in (self.graph.get_node(i) for i in fresh_ids):
                if node is None:
                    continue
                if node_type == "WORKING":
                    node.activation_count = 2
                elif confidence >= 0.95:
                    node.activation_count = 3
                elif confidence >= 0.85:
                    node.activation_count = 2
                else:
                    node.activation_count = 1
                node.metadata["signal_strength"] = (
                    "strong" if confidence >= 0.95
                    else "moderate" if confidence >= 0.85
                    else "weak"
                )
                # First session to see this node
                node.distinct_sessions = 1
                node.metadata["sessions_seen"] = [self.session_id]
                # Provenance: the raw turns this node was extracted from.
                if source_obs_ids:
                    node.metadata["source_obs_ids"] = sorted(set(source_obs_ids))
                # Structured fields for aggregation and duration queries
                node.metadata["occurrence_count"] = 1
                start_date = (nd.get("start_date") or "").strip()
                if start_date:
                    node.metadata["start_date"] = start_date
                amount = (nd.get("amount") or "").strip()
                if amount:
                    node.metadata["amount"] = amount

            # Implicit supersession/refinement: detect conflicts or elaborations without
            # an explicit supersedes_hint.
            #
            # SUPERSEDES: numeric value changes ("pre-approval is $400k" vs "$350k") —
            #   the old value is wrong; archive it.
            # REFINES: new content is more specific than old content but doesn't contradict
            #   it ("uses FastAPI with PostgreSQL" vs "uses FastAPI") — old value still
            #   valid; add a REFINES edge without archiving.
            if not supersedes_hint:
                implicit_old = self._find_similar(content, threshold=0.45)
                if implicit_old and implicit_old.id not in fresh_ids and implicit_old.zone == "active":
                    old_val = _extract_numeric_value(implicit_old.content)
                    new_val = _extract_numeric_value(content)
                    if (old_val is not None and new_val is not None
                            and abs(old_val - new_val) > 1e-9):
                        # Numeric conflict → SUPERSEDES, archive old node
                        from ..schema import ZONE_ARCHIVED, now_iso as _now_iso2
                        implicit_old.zone = ZONE_ARCHIVED
                        implicit_old.superseded_at = _now_iso2()
                        self.graph.add_edge(node_id, implicit_old.id, EdgeType.SUPERSEDES, weight=0.95)
                    elif _is_elaboration(implicit_old.content, content):
                        # New content adds specificity without contradiction → REFINES
                        self.graph.add_edge(node_id, implicit_old.id, EdgeType.REFINES, weight=0.80)

        # Write edges
        for ed in edges_data:
            src_content = (ed.get("source_content") or "").strip()
            tgt_content = (ed.get("target_content") or "").strip()
            src_id = content_to_id.get(src_content)
            tgt_id = content_to_id.get(tgt_content)
            if not src_id or not tgt_id:
                continue

            try:
                edge_type = EdgeType(ed.get("type", "RELATED_TO").upper())
            except ValueError:
                edge_type = EdgeType.RELATED_TO

            weight = float(ed.get("weight", 0.8))
            self.graph.add_edge(src_id, tgt_id, edge_type, weight=weight)

    def _merge_into(self, existing, nd: dict, source_obs_ids: list[str], reinforce: bool) -> None:
        """Record that ``existing`` was seen again: counts, sessions, provenance."""
        if reinforce:
            existing.activation_count += 1
            existing.last_activated = now_iso()
        # Increment occurrence count — each reinforcement is a new instance
        existing.metadata["occurrence_count"] = existing.metadata.get("occurrence_count", 1) + 1
        # Update amount if a newer value is provided
        new_amount = (nd.get("amount") or "").strip()
        if new_amount:
            existing.metadata["amount"] = new_amount
        # Track session diversity: increment distinct_sessions only if this
        # session hasn't already contributed to this node.
        sessions_seen: list = existing.metadata.get("sessions_seen") or []
        if self.session_id not in sessions_seen:
            sessions_seen = list(sessions_seen) + [self.session_id]
            existing.metadata["sessions_seen"] = sessions_seen
            existing.distinct_sessions = len(sessions_seen)
        # A reinforced node now derives from these turns too — every one
        # of them has to be erasable along with it.
        if source_obs_ids:
            prior: list = existing.metadata.get("source_obs_ids") or []
            existing.metadata["source_obs_ids"] = sorted(set(prior) | set(source_obs_ids))

    def _infer_implicit_preferences(self, extracted_nodes: list[dict]) -> list[dict]:
        """
        Second-pass inference: given nodes extracted from this batch, ask the LLM
        to identify any preferences implied by behaviors/choices that weren't
        explicitly stated as preferences.

        Only runs if infer_implicit=True. Returns node dicts ready for _write().
        """
        # Only reason over events/concepts/entities with sufficient confidence
        source_nodes = [
            n for n in extracted_nodes
            if n.get("type", "").upper() in ("EVENT", "CONCEPT", "ENTITY")
            and float(n.get("confidence", 0)) >= 0.7
        ]
        if len(source_nodes) < 2:
            return []

        facts = "\n".join(f"- [{n['type'].upper()}] {n['content']}" for n in source_nodes)

        raw: dict | None = None
        try:
            if self.backend == "ollama":
                import ollama
                resp = ollama.chat(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": _IMPLICIT_PREF_SYSTEM},
                        {"role": "user", "content": f"Facts:\n{facts}"},
                    ],
                    format="json",
                    think=False,
                    options={"temperature": 0.1},
                )
                raw = parse_llm_json(resp["message"]["content"])
            elif self.backend == "anthropic":
                import anthropic
                client = anthropic.Anthropic(api_key=self.api_key)
                resp = client.messages.create(
                    model=self.model,
                    max_tokens=1024,
                    system=_IMPLICIT_PREF_SYSTEM,
                    messages=[{"role": "user", "content": f"Facts:\n{facts}"}],
                )
                raw = parse_llm_json(response_text(resp))
            elif self.backend == "openai":
                import httpx
                r = httpx.post(
                    f"{self.base_url.rstrip('/')}/v1/chat/completions",
                    json={
                        "model": self.model,
                        "messages": [
                            {"role": "system", "content": _IMPLICIT_PREF_SYSTEM},
                            {"role": "user", "content": f"Facts:\n{facts}"},
                        ],
                        "temperature": 0.1,
                        "response_format": {"type": "json_object"},
                    },
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    timeout=LLM_TIMEOUT,
                )
                r.raise_for_status()
                raw = parse_llm_json(r.json()["choices"][0]["message"]["content"])
        except Exception:
            return []

        if not raw:
            return []

        inferred = raw.get("inferred_preferences", [])
        return [
            {
                "type": "PREFERENCE",
                "content": p.get("content", "").strip(),
                "tags": ["inferred"],
                "confidence": float(p.get("confidence", 0.7)),
            }
            for p in inferred
            if p.get("content", "").strip() and float(p.get("confidence", 0)) >= 0.7
        ]

    def _find_similar(self, content: str, threshold: float = 0.85):
        """
        Fuzzy dedup: return an existing node if its content is very similar
        to the new content.

        Uses FTS to get a small candidate set first (fast path), then computes
        Jaccard similarity only on those candidates. Falls back to an in-memory
        scan when FTS returns no results — covers nodes added in the current
        extraction batch that haven't been flushed to SQLite yet.
        """
        from .. import store
        from ..activation import _fts_query

        a = set(content.lower().split())
        if not a:
            return None

        fts_q = _fts_query(content, n=8)
        candidate_ids = store.search_fts(fts_q, self.db_path, limit=20) if fts_q else []

        # Fast path: check FTS candidates
        for node_id in candidate_ids:
            node = self.graph.get_node(node_id)
            if not node:
                continue
            b = set(node.content.lower().split())
            if not b:
                continue
            if len(a & b) / len(a | b) >= threshold:
                return node

        # Fallback: in-memory scan for nodes not yet flushed to SQLite
        # (e.g. nodes written in the current extraction batch)
        indexed = set(candidate_ids)
        for node in self.graph.all_nodes():
            if node.id in indexed:
                continue  # already checked above
            b = set(node.content.lower().split())
            if not b:
                continue
            if len(a & b) / len(a | b) >= threshold:
                return node

        return None
