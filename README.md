# ScopeDeck

A minimal, deploy-ready **Client Proposal Portal** built with FastAPI, SQLite, server-rendered Jinja2 templates (Tailwind CSS CDN), and an embedded **MCP server** (`FastMCP` over Streamable HTTP) mounted at `/mcp`.

- **Zero AI inside the app** — no OpenAI, Anthropic, or LLM SDKs/API keys anywhere.
- **Single deployable service** — one HTTPS URL serves both the web portal and the `/mcp` endpoint.
- **Auto-initialized SQLite DB** — seeds 1 sample proposal (`B2B Onboarding Flow Redesign` for `Northstar Payments`) automatically on first startup when empty.

---

## Project Structure

```text
.
├── app/
│   ├── __init__.py
│   ├── config.py          # DATABASE_PATH, BASE_URL, currency formatting
│   ├── db.py              # SQLite schema, auto-init, seed data, CRUD helpers
│   ├── mcp_server.py      # FastMCP server exposing the 5 proposal tools
│   ├── main.py            # FastAPI app, web routes, lifespan, /mcp mount
│   └── templates/
│       ├── base.html      # Shared layout (Tailwind CSS CDN)
│       ├── dashboard.html # GET /
│       ├── editor.html    # GET /proposals/{id}
│       └── public.html    # GET /p/{id}
├── requirements.txt
├── Procfile               # Railway / Heroku start command
├── render.yaml            # Render Blueprint config
└── README.md
```

---

## Local Run Instructions

Requires Python 3.10+.

```bash
# 1. Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Start the server
uvicorn app.main:app --reload --port 8000
```

Open in your browser:
- Dashboard: `http://localhost:8000/`
- Seeded Proposal Editor: `http://localhost:8000/proposals/fintech-onboarding-redesign`
- Seeded Public Client View: `http://localhost:8000/p/fintech-onboarding-redesign`
- Health Check: `http://localhost:8000/health`
- MCP Endpoint (Streamable HTTP): `http://localhost:8000/mcp`

---

## Deploy on Render or Railway

### Option A: Render (via `render.yaml`)
1. Push this repository to GitHub.
2. In Render Dashboard, click **New → Blueprint** and select the repo.
3. Render automatically reads `render.yaml` and deploys the single web service.
4. Set `BASE_URL` to your deployed URL (e.g. `https://scopedeck.onrender.com`), or leave it blank to fall back to `RENDER_EXTERNAL_URL`.
   *(Tip: for persistence across redeploys, attach a Render Disk and point `DATABASE_PATH` to a path inside the disk, e.g. `/var/data/scopedeck.db`.)*

### Option B: Railway (via `Procfile`)
1. Push this repository to GitHub.
2. In Railway, click **New Project → Deploy from GitHub Repo**.
3. Railway detects `requirements.txt` and `Procfile` automatically.
4. Add environment variables:
   - `BASE_URL`: your Railway HTTPS URL (e.g. `https://scopedeck-production.up.railway.app`)
   - `DATABASE_PATH` *(optional)*: path on a mounted Railway Volume (e.g. `/data/scopedeck.db`)

---

## Connect `/mcp` to Claude

### Claude.ai (Web / Desktop Connectors — Remote MCP)
1. Deploy ScopeDeck to Render or Railway so you have a public HTTPS URL (e.g. `https://your-app.onrender.com`).
2. Open **Claude.ai → Settings → Connectors**.
3. Click **Add custom connector**.
4. Enter:
   - **Name:** `ScopeDeck`
   - **Remote MCP server URL:** `https://your-app.onrender.com/mcp`
5. Click **Add** and verify the 5 tools appear in the connector list.

### Claude Desktop (via `claude_desktop_config.json`)
If you are connecting Claude Desktop directly to a local or remote Streamable HTTP MCP server, use `mcp-remote` (requires Node.js):

1. Open your config file:
   - **macOS:** `~/Library/Application Support/Claude/claude_desktop_config.json`
   - **Windows:** `%APPDATA%\Claude\claude_desktop_config.json`
2. Add ScopeDeck under `mcpServers`:

```json
{
  "mcpServers": {
    "scopedeck": {
      "command": "npx",
      "args": [
        "-y",
        "mcp-remote",
        "https://your-app.onrender.com/mcp"
      ]
    }
  }
}
```

*(For local testing, replace the URL with `http://localhost:8000/mcp` and pass `--allow-http` after the URL.)*

3. Restart Claude Desktop.

---

## Web Routes

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/` | Dashboard listing all proposals with Draft / Published / Approved badges |
| `POST` | `/proposals/new` | Create a new draft proposal manually and open the editor |
| `GET` | `/proposals/{id}` | Human editor (edit title, client, summary, milestones, reorder, live total, Save, Publish, Copy Share Link) |
| `POST` | `/proposals/{id}/edit` | Save proposal edits and milestones |
| `POST` | `/proposals/{id}/publish` | Change proposal status to `published` |
| `POST` | `/proposals/{id}/delete` | Delete a proposal |
| `GET` | `/p/{id}` | Public read-only client proposal view |
| `POST` | `/p/{id}/approve` | Client approval action (flips status to `approved`) |
| `GET` | `/health` | Health check returning `{"status": "ok"}` |

## MCP Tools (mounted at `/mcp`)

1. `create_proposal(title, client_name, summary, milestones, currency="USD")` — Saves a draft proposal and returns its `id`, `editor_url`, and `public_url`.
2. `list_proposals()` — Returns all proposals with `id`, `title`, `client_name`, `status`, `currency`, and `total_amount`.
3. `get_proposal(proposal_id)` — Returns full proposal details and ordered milestones.
4. `update_proposal(proposal_id, title=None, summary=None, milestones=None)` — Updates an existing draft proposal.
5. `publish_proposal(proposal_id)` — Marks a proposal as `published` and returns its public client URL.
