from __future__ import annotations

import json
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from starlette.types import ASGIApp, Receive, Scope, Send

from app import db
from app.config import CURRENCY_SYMBOLS, SUPPORTED_CURRENCIES, format_money
from app.mcp_server import mcp

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def _format_date(iso_str: str | None) -> str:
    if not iso_str:
        return ""
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.strftime("%b %d, %Y")
    except ValueError:
        return iso_str[:10]


templates.env.filters["money"] = format_money
templates.env.filters["short_date"] = _format_date
templates.env.globals["CURRENCY_SYMBOLS"] = CURRENCY_SYMBOLS
templates.env.globals["SUPPORTED_CURRENCIES"] = SUPPORTED_CURRENCIES


class _NormalizeMcpPathMiddleware:
    """Rewrite exact `/mcp` requests to `/mcp/` to avoid 307 redirects on POST."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope.get("path") == "/mcp":
            scope = dict(scope)
            scope["path"] = "/mcp/"
            if scope.get("raw_path") == b"/mcp":
                scope["raw_path"] = b"/mcp/"
        await self.app(scope, receive, send)


mcp_app = mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    if hasattr(mcp, "session_manager"):
        async with mcp.session_manager.run():
            yield
    else:  # pragma: no cover - older mcp SDK fallback
        yield


app = FastAPI(
    title="ScopeDeck",
    description="Minimal Client Proposal Portal with MCP Server",
    lifespan=lifespan,
)
app.add_middleware(_NormalizeMcpPathMiddleware)


def _request_base_url(request: Request) -> str:
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}".rstrip("/")


@app.get("/health")
async def health_check() -> JSONResponse:
    return JSONResponse({"status": "ok", "service": "scopedeck"})


@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request) -> HTMLResponse:
    proposals = db.list_proposals()
    counts = {
        "total": len(proposals),
        "draft": sum(1 for p in proposals if p["status"] == "draft"),
        "published": sum(1 for p in proposals if p["status"] == "published"),
        "approved": sum(1 for p in proposals if p["status"] == "approved"),
    }
    base_url = _request_base_url(request)
    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "proposals": proposals,
            "counts": counts,
            "mcp_url": f"{base_url}/mcp",
        },
    )


@app.post("/proposals/new")
async def create_manual_proposal() -> RedirectResponse:
    proposal = db.create_proposal(
        title="Untitled Proposal",
        client_name="New Client",
        summary="",
        milestones=[
            {
                "title": "Phase 1: Kickoff & Discovery",
                "deliverables": "",
                "amount": 0,
                "timeline": "Week 1–2",
            }
        ],
        currency="USD",
    )
    return RedirectResponse(url=f"/proposals/{proposal['id']}", status_code=303)


@app.get("/proposals/{proposal_id}", response_class=HTMLResponse)
async def editor(request: Request, proposal_id: str) -> HTMLResponse:
    proposal = db.get_proposal(proposal_id)
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    base_url = _request_base_url(request)
    saved = request.query_params.get("saved") == "1"
    published = request.query_params.get("published") == "1"
    return templates.TemplateResponse(
        request=request,
        name="editor.html",
        context={
            "proposal": proposal,
            "public_url": f"{base_url}/p/{proposal_id}",
            "saved": saved,
            "published": published,
        },
    )


@app.post("/proposals/{proposal_id}/edit")
async def edit_proposal(
    proposal_id: str,
    title: str = Form(...),
    client_name: str = Form(...),
    summary: str = Form(""),
    currency: str = Form("USD"),
    milestones_json: str = Form("[]"),
) -> RedirectResponse:
    existing = db.get_proposal(proposal_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Proposal not found")

    try:
        raw_milestones: Any = json.loads(milestones_json) if milestones_json.strip() else []
        if not isinstance(raw_milestones, list):
            raw_milestones = []
    except json.JSONDecodeError:
        raw_milestones = existing["milestones"]

    db.update_proposal(
        proposal_id,
        title=title,
        client_name=client_name,
        summary=summary,
        currency=currency,
        milestones=raw_milestones,
    )
    return RedirectResponse(url=f"/proposals/{proposal_id}?saved=1", status_code=303)


@app.post("/proposals/{proposal_id}/publish")
async def publish_proposal_route(proposal_id: str) -> RedirectResponse:
    existing = db.get_proposal(proposal_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Proposal not found")
    if existing["status"] != "approved":
        db.set_proposal_status(proposal_id, "published")
    return RedirectResponse(url=f"/proposals/{proposal_id}?published=1", status_code=303)


@app.post("/proposals/{proposal_id}/delete")
async def delete_proposal_route(proposal_id: str) -> RedirectResponse:
    deleted = db.delete_proposal(proposal_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Proposal not found")
    return RedirectResponse(url="/", status_code=303)


@app.get("/p/{proposal_id}", response_class=HTMLResponse)
async def public_proposal(request: Request, proposal_id: str) -> HTMLResponse:
    proposal = db.get_proposal(proposal_id)
    if not proposal:
        raise HTTPException(status_code=404, detail="Proposal not found")
    just_approved = request.query_params.get("approved") == "1"
    return templates.TemplateResponse(
        request=request,
        name="public.html",
        context={
            "proposal": proposal,
            "just_approved": just_approved,
        },
    )


@app.post("/p/{proposal_id}/approve")
async def approve_proposal(proposal_id: str) -> RedirectResponse:
    existing = db.get_proposal(proposal_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Proposal not found")
    db.set_proposal_status(proposal_id, "approved")
    return RedirectResponse(url=f"/p/{proposal_id}?approved=1", status_code=303)


# Mount the FastMCP Streamable HTTP app at /mcp
app.mount("/mcp", mcp_app)
