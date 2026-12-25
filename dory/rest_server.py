"""
Dory REST Server — HTTP API for browser extensions and non-MCP clients.

Runs on localhost:7341 by default. Wraps the same session.query/observe
functions used by the MCP server.

Start with: dory serve [--port 7341]

Every endpoint except /health needs the access key, sent as
``Authorization: Bearer <key>``. The key is created on first start in
~/.dory/serve.key (readable only by you); DORY_SERVE_KEY overrides it.
No CORS headers are sent, so web pages cannot read responses. The browser
extension does not need them: its host permission covers the server.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from typing import Optional

from importlib.metadata import version as _pkg_version

try:
    from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
    from pydantic import BaseModel
except ImportError as e:
    raise ImportError(
        "REST server requires fastapi and uvicorn: pip install dory-memory[serve]"
    ) from e

from .graph import Graph
from .schema import NodeType
from .store import DEFAULT_GRAPH_PATH
from . import session

try:
    _version = _pkg_version("dory-memory")
except Exception:
    _version = "0.0.0"


def _db_path() -> Path:
    env = os.environ.get("DORY_DB_PATH")
    return Path(env) if env else DEFAULT_GRAPH_PATH


def _graph() -> Graph:
    return Graph(path=_db_path())


def key_path() -> Path:
    return DEFAULT_GRAPH_PATH.parent / "serve.key"


def load_key() -> str:
    """Return the access key, creating it on first use."""
    env = os.environ.get("DORY_SERVE_KEY", "").strip()
    if env:
        return env
    path = key_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        # Created with owner-only permissions, never widened and then narrowed.
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        key = path.read_text(encoding="utf-8").strip()
        if not key:
            raise RuntimeError(f"{path} is empty. Delete it and start again to create a new key.")
        return key
    key = secrets.token_urlsafe(32)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(key + "\n")
    return key


# These stay at module level: FastAPI cannot resolve the annotations of a class
# defined inside create_app, and would read the body as a query parameter.
class ObserveRequest(BaseModel):
    content: str
    node_type: str = "CONCEPT"


class UpdateRequest(BaseModel):
    id: str
    content: str


class IngestRequest(BaseModel):
    user_turn: str
    assistant_turn: str = ""
    session_id: str = ""


def create_app(key: str | None = None) -> FastAPI:
    expected = f"Bearer {key or load_key()}".encode()

    def require_key(request: Request, authorization: str = Header("")) -> None:
        if request.url.path == "/health":
            return
        if not secrets.compare_digest(authorization.encode(), expected):
            raise HTTPException(
                status_code=401,
                detail="Missing or wrong access key",
                headers={"WWW-Authenticate": "Bearer"},
            )

    # Applied to the whole app so a new endpoint is protected by default.
    app = FastAPI(
        title="Dory Memory API", version=_version, dependencies=[Depends(require_key)]
    )

    # ------------------------------------------------------------------
    # Routes
    # ------------------------------------------------------------------

    @app.get("/health")
    def health():
        # Open to anyone who can reach the port, so it says nothing about the user.
        return {"ok": True, "version": _version}

    @app.get("/query")
    def query(
        topic: str = Query(..., description="Natural language query topic"),
        reference_date: str = Query("", description="ISO date for duration hints"),
        budget_tokens: int = Query(session.DEFAULT_BUDGET_TOKENS, description="Upper bound on result size"),
        with_ids: bool = Query(True, description="Include #ids (expand them with /get)"),
    ):
        graph = _graph()
        context = session.query(
            topic, graph, reference_date=reference_date,
            budget_tokens=budget_tokens, with_ids=with_ids,
        )
        node_count = len([n for n in graph.all_nodes() if n.zone == "active"])
        return {"context": context, "node_count": node_count}

    @app.post("/observe")
    def observe(req: ObserveRequest):
        try:
            ntype = NodeType(req.node_type.upper())
        except ValueError:
            valid = [t.value for t in NodeType]
            raise HTTPException(
                status_code=400,
                detail=f"Invalid node_type '{req.node_type}'. Valid: {valid}",
            )
        graph = _graph()
        report: dict = {}
        ids = session.observe_many(req.content, ntype, graph, report=report)
        graph.save()
        return {
            "id": ids[0] if ids else "",
            "ids": ids,
            "reinforced": report.get("reinforced", []),
            "replaced": report.get("replaced", {}),
            "node_type": ntype.value,
            "content": req.content,
        }

    @app.get("/get")
    def get(ids: str = Query(..., description="Comma- or space-separated node ids")):
        graph = _graph()
        return {"text": session.get([i for i in ids.replace(",", " ").split() if i], graph)}

    @app.post("/update")
    def update(req: UpdateRequest):
        graph = _graph()
        try:
            new_id = session.update(req.id, req.content, graph)
        except KeyError as e:
            raise HTTPException(status_code=404, detail=e.args[0])
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        graph.save()
        return {"old_id": req.id.lstrip("#"), "id": new_id}

    @app.post("/ingest")
    def ingest(req: IngestRequest):
        """
        Run Observer extraction on a conversation turn pair.
        Sends both turns to Anthropic, using $DORY_MODEL if it is set. The
        browser extension calls this only when the user has turned it on.
        """
        from .pipeline.observer import Observer

        graph = _graph()
        api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        if not api_key:
            raise HTTPException(
                status_code=503,
                detail="ANTHROPIC_API_KEY not set — extraction unavailable",
            )

        obs = Observer(
            graph=graph,
            model=os.environ.get("DORY_MODEL", "claude-haiku-4-5-20251001"),
            backend="anthropic",
            api_key=api_key,
            session_id=req.session_id or None,
            threshold=2,  # extract after both turns are buffered
        )
        if req.user_turn:
            obs.add_turn("user", req.user_turn)
        if req.assistant_turn:
            obs.add_turn("assistant", req.assistant_turn)

        result = obs.flush()
        obs.close()
        if result["errors"]:
            raise HTTPException(status_code=502, detail="Extraction failed; see the server log")
        return {"nodes_extracted": result.get("nodes_written", 0)}

    @app.get("/stats")
    def stats():
        graph = _graph()
        s = graph.stats()
        core = sorted(
            [n for n in graph.all_nodes() if n.is_core],
            key=lambda n: -n.salience,
        )[:10]
        return {
            "nodes": s["nodes"],
            "edges": s["edges"],
            "core_nodes": s["core_nodes"],
            "top_core": [
                {"id": n.id, "type": n.type.value, "content": n.content, "salience": round(n.salience, 3)}
                for n in core
            ],
        }

    @app.get("/nodes")
    def nodes(
        type: Optional[str] = Query(None, description="Filter by node type (e.g. PREFERENCE)"),
        limit: int = Query(50, description="Max nodes to return"),
    ):
        graph = _graph()
        all_nodes = [n for n in graph.all_nodes() if n.zone == "active"]
        if type:
            all_nodes = [n for n in all_nodes if n.type.value == type.upper()]
        all_nodes.sort(key=lambda n: -n.salience)
        return {
            "nodes": [
                {
                    "id": n.id,
                    "type": n.type.value,
                    "content": n.content,
                    "salience": round(n.salience, 3),
                    "is_core": n.is_core,
                    "created_at": n.created_at,
                }
                for n in all_nodes[:limit]
            ],
            "total": len(all_nodes),
        }

    return app
