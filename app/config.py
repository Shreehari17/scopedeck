import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# Database path — override with DATABASE_PATH env var on Render/Railway
# (e.g. a mounted persistent disk path like /var/data/scopedeck.db).
DATABASE_PATH = os.environ.get("DATABASE_PATH", str(BASE_DIR / "scopedeck.db"))

# Public base URL used by MCP tools when returning editor / client links.
# Set BASE_URL on Render/Railway (e.g. https://scopedeck.onrender.com).
# On Render, RENDER_EXTERNAL_URL is injected automatically as a fallback.
def get_base_url() -> str:
    for var in ("BASE_URL", "RENDER_EXTERNAL_URL", "RAILWAY_STATIC_URL"):
        val = os.environ.get(var, "").strip().rstrip("/")
        if val:
            if not val.startswith(("http://", "https://")):
                val = f"https://{val}"
            return val
    port = os.environ.get("PORT", "8000")
    return f"http://localhost:{port}"


SUPPORTED_CURRENCIES = ["USD", "INR", "EUR", "GBP", "SGD", "AUD", "CAD"]

CURRENCY_SYMBOLS = {
    "USD": "$",
    "INR": "₹",
    "EUR": "€",
    "GBP": "£",
    "SGD": "S$",
    "AUD": "A$",
    "CAD": "C$",
}


def format_money(amount: float | int | None, currency: str = "USD") -> str:
    value = float(amount or 0)
    code = (currency or "USD").upper()
    symbol = CURRENCY_SYMBOLS.get(code, f"{code} ")
    if value.is_integer():
        return f"{symbol}{int(value):,}"
    return f"{symbol}{value:,.2f}"
