from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

from app import db
from app.config import get_base_url

try:
    from mcp.server.transport_security import TransportSecuritySettings

    _TRANSPORT_SECURITY = TransportSecuritySettings(
        enable_dns_rebinding_protection=False
    )
except ImportError:  # pragma: no cover - older mcp SDK fallback
    _TRANSPORT_SECURITY = None


def _build_mcp() -> FastMCP:
    kwargs: dict[str, Any] = {
        "stateless_http": True,
        "streamable_http_path": "/",
    }
    if _TRANSPORT_SECURITY is not None:
        kwargs["transport_security"] = _TRANSPORT_SECURITY
    try:
        return FastMCP("ScopeDeck", **kwargs)
    except TypeError:  # pragma: no cover - older mcp SDK fallback
        return FastMCP("ScopeDeck")


mcp = _build_mcp()


class MilestoneInput(BaseModel):
    title: str = Field(..., description="Short name of the milestone or phase.")
    deliverables: str = Field(
        default="", description="Description of concrete outputs included in this phase."
    )
    amount: float = Field(default=0, ge=0, description="Fee amount for this milestone.")
    timeline: str = Field(
        default="", description="Estimated duration or window (e.g. 'Week 1–2')."
    )


def _milestones_to_dicts(
    milestones: list[MilestoneInput] | list[dict[str, Any]] | None,
) -> list[dict[str, Any]] | None:
    if milestones is None:
        return None
    result: list[dict[str, Any]] = []
    for item in milestones:
        if isinstance(item, BaseModel):
            result.append(item.model_dump())
        elif isinstance(item, dict):
            result.append(item)
    return result


@mcp.tool()
def create_proposal(
    title: str,
    client_name: str,
    summary: str,
    milestones: list[MilestoneInput],
    currency: str = "USD",
) -> dict[str, Any]:
    """Save a new draft client proposal and return its ID, editor URL, and public link."""
    proposal = db.create_proposal(
        title=title,
        client_name=client_name,
        summary=summary,
        milestones=_milestones_to_dicts(milestones),
        currency=currency,
    )
    base_url = get_base_url()
    pid = proposal["id"]
    return {
        "id": pid,
        "status": proposal["status"],
        "currency": proposal["currency"],
        "total_amount": proposal["total_amount"],
        "editor_url": f"{base_url}/proposals/{pid}",
        "public_url": f"{base_url}/p/{pid}",
    }


@mcp.tool()
def list_proposals() -> list[dict[str, Any]]:
    """Return all proposals with id, title, client_name, status, and total_amount."""
    rows = db.list_proposals()
    return [
        {
            "id": r["id"],
            "title": r["title"],
            "client_name": r["client_name"],
            "status": r["status"],
            "currency": r["currency"],
            "total_amount": r["total_amount"],
        }
        for r in rows
    ]


@mcp.tool()
def get_proposal(proposal_id: str) -> dict[str, Any]:
    """Return full proposal details and its ordered milestones."""
    proposal = db.get_proposal(proposal_id)
    if not proposal:
        raise ValueError(f"Proposal '{proposal_id}' not found.")
    base_url = get_base_url()
    pid = proposal["id"]
    return {
        **proposal,
        "editor_url": f"{base_url}/proposals/{pid}",
        "public_url": f"{base_url}/p/{pid}",
    }


@mcp.tool()
def update_proposal(
    proposal_id: str,
    title: str | None = None,
    summary: str | None = None,
    milestones: list[MilestoneInput] | None = None,
) -> dict[str, Any]:
    """Update an existing draft proposal's title, summary, and/or milestones."""
    existing = db.get_proposal(proposal_id)
    if not existing:
        raise ValueError(f"Proposal '{proposal_id}' not found.")
    if existing["status"] != "draft":
        raise ValueError(
            f"Proposal '{proposal_id}' is '{existing['status']}'. Only draft proposals can be updated via MCP."
        )
    updated = db.update_proposal(
        proposal_id,
        title=title,
        summary=summary,
        milestones=_milestones_to_dicts(milestones),
    )
    assert updated is not None
    base_url = get_base_url()
    pid = updated["id"]
    return {
        **updated,
        "editor_url": f"{base_url}/proposals/{pid}",
        "public_url": f"{base_url}/p/{pid}",
    }


@mcp.tool()
def publish_proposal(proposal_id: str) -> dict[str, Any]:
    """Mark a proposal as published and return its public client URL."""
    existing = db.get_proposal(proposal_id)
    if not existing:
        raise ValueError(f"Proposal '{proposal_id}' not found.")
    if existing["status"] == "approved":
        proposal = existing
    else:
        proposal = db.set_proposal_status(proposal_id, "published")
        assert proposal is not None
    base_url = get_base_url()
    pid = proposal["id"]
    return {
        "id": pid,
        "title": proposal["title"],
        "status": proposal["status"],
        "public_url": f"{base_url}/p/{pid}",
        "editor_url": f"{base_url}/proposals/{pid}",
    }
