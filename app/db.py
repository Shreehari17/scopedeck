from __future__ import annotations

import os
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from app.config import DATABASE_PATH

VALID_STATUSES = ("draft", "published", "approved")


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _slugify(text: str, max_len: int = 32) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (text or "proposal").lower()).strip("-")
    slug = slug[:max_len].strip("-") or "proposal"
    return f"{slug}-{secrets.token_hex(3)}"


def _ensure_parent_dir(db_path: str) -> None:
    parent = os.path.dirname(os.path.abspath(db_path))
    if parent:
        os.makedirs(parent, exist_ok=True)


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    _ensure_parent_dir(DATABASE_PATH)
    conn = sqlite3.connect(DATABASE_PATH, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS proposals (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                client_name TEXT NOT NULL,
                summary TEXT NOT NULL DEFAULT '',
                currency TEXT NOT NULL DEFAULT 'USD',
                status TEXT NOT NULL DEFAULT 'draft'
                    CHECK (status IN ('draft', 'published', 'approved')),
                total_amount REAL NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS milestones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                proposal_id TEXT NOT NULL,
                title TEXT NOT NULL,
                deliverables TEXT NOT NULL DEFAULT '',
                amount REAL NOT NULL DEFAULT 0,
                timeline TEXT NOT NULL DEFAULT '',
                sort_order INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (proposal_id) REFERENCES proposals (id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_milestones_proposal
                ON milestones (proposal_id, sort_order, id);
            """
        )

        count = conn.execute("SELECT COUNT(*) FROM proposals").fetchone()[0]
        if count == 0:
            _seed_sample_proposal(conn)


def _seed_sample_proposal(conn: sqlite3.Connection) -> None:
    now = _now_iso()
    proposal_id = "fintech-onboarding-redesign"
    milestones = [
        (
            proposal_id,
            "Discovery & UX Audit",
            "Stakeholder interviews, funnel drop-off review, heuristic audit of existing KYC flow, and revised user journey map.",
            2500.0,
            "Week 1–2",
            0,
        ),
        (
            proposal_id,
            "Interactive Prototype & Design System",
            "High-fidelity Figma screens for web & mobile onboarding, reusable component library, and clickable prototype for user testing.",
            4500.0,
            "Week 3–5",
            1,
        ),
        (
            proposal_id,
            "Frontend Implementation & Handoff",
            "Responsive React/Tailwind implementation of the approved onboarding screens, analytics event wiring, QA, and documentation.",
            5000.0,
            "Week 6–8",
            2,
        ),
    ]
    total = sum(m[3] for m in milestones)
    conn.execute(
        """
        INSERT INTO proposals (id, title, client_name, summary, currency, status, total_amount, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            proposal_id,
            "B2B Onboarding Flow Redesign",
            "Northstar Payments",
            (
                "A focused 8-week engagement to streamline Northstar Payments' merchant "
                "onboarding and KYC verification experience. The goal is to cut average "
                "activation time in half while maintaining full compliance clarity across "
                "desktop and mobile."
            ),
            "USD",
            "published",
            total,
            now,
            now,
        ),
    )
    conn.executemany(
        """
        INSERT INTO milestones (proposal_id, title, deliverables, amount, timeline, sort_order)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        milestones,
    )


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {k: row[k] for k in row.keys()}


def _normalize_milestones(milestones: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for idx, raw in enumerate(milestones or []):
        title = str(raw.get("title", "")).strip()
        deliverables = str(raw.get("deliverables", "")).strip()
        timeline = str(raw.get("timeline", "")).strip()
        try:
            amount = float(raw.get("amount", 0) or 0)
        except (TypeError, ValueError):
            amount = 0.0
        if amount < 0:
            amount = 0.0
        # Skip completely empty rows submitted from the UI
        if not title and not deliverables and not timeline and amount == 0:
            continue
        normalized.append(
            {
                "title": title or f"Milestone {idx + 1}",
                "deliverables": deliverables,
                "amount": round(amount, 2),
                "timeline": timeline,
                "sort_order": idx,
            }
        )
    return normalized


def list_proposals() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT p.*, COUNT(m.id) AS milestone_count
            FROM proposals p
            LEFT JOIN milestones m ON m.proposal_id = p.id
            GROUP BY p.id
            ORDER BY p.updated_at DESC, p.created_at DESC
            """
        ).fetchall()
        return [_row_to_dict(r) for r in rows]


def get_proposal(proposal_id: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM proposals WHERE id = ?",
            (proposal_id,),
        ).fetchone()
        if not row:
            return None
        proposal = _row_to_dict(row)
        m_rows = conn.execute(
            """
            SELECT id, proposal_id, title, deliverables, amount, timeline, sort_order
            FROM milestones
            WHERE proposal_id = ?
            ORDER BY sort_order ASC, id ASC
            """,
            (proposal_id,),
        ).fetchall()
        proposal["milestones"] = [_row_to_dict(m) for m in m_rows]
        return proposal


def create_proposal(
    title: str,
    client_name: str,
    summary: str = "",
    milestones: list[dict[str, Any]] | None = None,
    currency: str = "USD",
) -> dict[str, Any]:
    clean_title = (title or "").strip() or "Untitled Proposal"
    clean_client = (client_name or "").strip() or "New Client"
    clean_summary = (summary or "").strip()
    clean_currency = (currency or "USD").strip().upper() or "USD"
    clean_milestones = _normalize_milestones(milestones)
    total_amount = round(sum(m["amount"] for m in clean_milestones), 2)
    now = _now_iso()
    proposal_id = _slugify(clean_title)

    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO proposals (id, title, client_name, summary, currency, status, total_amount, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 'draft', ?, ?, ?)
            """,
            (
                proposal_id,
                clean_title,
                clean_client,
                clean_summary,
                clean_currency,
                total_amount,
                now,
                now,
            ),
        )
        for idx, m in enumerate(clean_milestones):
            conn.execute(
                """
                INSERT INTO milestones (proposal_id, title, deliverables, amount, timeline, sort_order)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    proposal_id,
                    m["title"],
                    m["deliverables"],
                    m["amount"],
                    m["timeline"],
                    idx,
                ),
            )

    return get_proposal(proposal_id)  # type: ignore[return-value]


def update_proposal(
    proposal_id: str,
    *,
    title: str | None = None,
    client_name: str | None = None,
    summary: str | None = None,
    currency: str | None = None,
    milestones: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    existing = get_proposal(proposal_id)
    if not existing:
        return None

    new_title = existing["title"] if title is None else (title.strip() or existing["title"])
    new_client = (
        existing["client_name"]
        if client_name is None
        else (client_name.strip() or existing["client_name"])
    )
    new_summary = existing["summary"] if summary is None else summary.strip()
    new_currency = (
        existing["currency"]
        if currency is None
        else (currency.strip().upper() or existing["currency"])
    )

    with get_conn() as conn:
        if milestones is not None:
            clean_milestones = _normalize_milestones(milestones)
            new_total = round(sum(m["amount"] for m in clean_milestones), 2)
            conn.execute("DELETE FROM milestones WHERE proposal_id = ?", (proposal_id,))
            for idx, m in enumerate(clean_milestones):
                conn.execute(
                    """
                    INSERT INTO milestones (proposal_id, title, deliverables, amount, timeline, sort_order)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        proposal_id,
                        m["title"],
                        m["deliverables"],
                        m["amount"],
                        m["timeline"],
                        idx,
                    ),
                )
        else:
            new_total = float(existing["total_amount"])

        conn.execute(
            """
            UPDATE proposals
            SET title = ?, client_name = ?, summary = ?, currency = ?, total_amount = ?, updated_at = ?
            WHERE id = ?
            """,
            (new_title, new_client, new_summary, new_currency, new_total, _now_iso(), proposal_id),
        )

    return get_proposal(proposal_id)


def set_proposal_status(proposal_id: str, status: str) -> dict[str, Any] | None:
    if status not in VALID_STATUSES:
        raise ValueError(f"Invalid status: {status}")
    with get_conn() as conn:
        cur = conn.execute(
            "UPDATE proposals SET status = ?, updated_at = ? WHERE id = ?",
            (status, _now_iso(), proposal_id),
        )
        if cur.rowcount == 0:
            return None
    return get_proposal(proposal_id)


def delete_proposal(proposal_id: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM proposals WHERE id = ?", (proposal_id,))
        return cur.rowcount > 0
