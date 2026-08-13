"""HostPilot — autonomous booking agent for vacation-rental hosts.

Taskmaster track: a guest inquiry comes in as free-form text (email/chat),
the agent autonomously parses dates & party size, checks the availability
calendar, quotes a price with seasonal rules, places a tentative booking
and drafts the reply — the host only reviews the outcome.
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime, timedelta

from google.adk.agents import Agent

# ---------------------------------------------------------------------------
# Demo property state (in production: Firestore).  Kept as a module-level
# store so the agent's actions have visible, persistent effects during a demo.
# ---------------------------------------------------------------------------

DATA_FILE = os.environ.get("HOSTPILOT_DATA", "/tmp/hostpilot_data.json")

# Firestore is used when running on Google Cloud (ADC available);
# falls back to a local JSON file for local development.
_USE_FIRESTORE = os.environ.get("HOSTPILOT_FIRESTORE", "").lower() in ("1", "true")
_fs_client = None


def _fs():
    global _fs_client
    if _fs_client is None:
        from google.cloud import firestore
        _fs_client = firestore.Client()
    return _fs_client

PROPERTY = {
    "name": "Villa Palmera",
    "location": "Rawai, Phuket",
    "bedrooms": 4,
    "max_guests": 8,
    "base_rate_usd": 350,          # nightly, low season
    "high_season_rate_usd": 520,   # Nov 1 – Apr 30
    "min_nights": 3,
    "cleaning_fee_usd": 80,
}


def _load() -> dict:
    if _USE_FIRESTORE:
        docs = _fs().collection("bookings").order_by("created").stream()
        return {"bookings": [d.to_dict() for d in docs]}
    try:
        with open(DATA_FILE) as f:
            return json.load(f)
    except Exception:
        return {"bookings": []}


def _save(state: dict) -> None:
    if _USE_FIRESTORE:
        for b in state["bookings"]:
            _fs().collection("bookings").document(b["id"]).set(b)
        return
    with open(DATA_FILE, "w") as f:
        json.dump(state, f, indent=2, default=str)


def _parse(d: str) -> date:
    return datetime.strptime(d, "%Y-%m-%d").date()


def _is_high_season(day: date) -> bool:
    return day.month >= 11 or day.month <= 4


# ---------------------------------------------------------------------------
# Tools — the agent's hands.  Each returns plain dicts the model can reason on.
# ---------------------------------------------------------------------------

def get_property_info() -> dict:
    """Return the property's facts: capacity, rates, minimum stay, location."""
    return PROPERTY


def check_availability(check_in: str, check_out: str) -> dict:
    """Check whether the villa is free for the given stay.

    Args:
        check_in: arrival date, YYYY-MM-DD.
        check_out: departure date, YYYY-MM-DD.
    """
    start, end = _parse(check_in), _parse(check_out)
    if end <= start:
        return {"available": False, "reason": "check_out must be after check_in"}
    state = _load()
    for b in state["bookings"]:
        b_start, b_end = _parse(b["check_in"]), _parse(b["check_out"])
        if start < b_end and b_start < end:
            return {
                "available": False,
                "reason": f"conflicts with booking {b['id']} ({b['check_in']}→{b['check_out']})",
                "conflicting_booking": b["id"],
            }
    return {"available": True, "nights": (end - start).days}


def quote_price(check_in: str, check_out: str, guests: int) -> dict:
    """Compute a full price quote for the stay, applying seasonal rates,
    long-stay discount and cleaning fee.

    Args:
        check_in: arrival date, YYYY-MM-DD.
        check_out: departure date, YYYY-MM-DD.
        guests: number of guests.
    """
    start, end = _parse(check_in), _parse(check_out)
    nights = (end - start).days
    if nights < PROPERTY["min_nights"]:
        return {"ok": False, "reason": f"minimum stay is {PROPERTY['min_nights']} nights"}
    if guests > PROPERTY["max_guests"]:
        return {"ok": False, "reason": f"max {PROPERTY['max_guests']} guests"}
    total = 0
    day = start
    while day < end:
        total += PROPERTY["high_season_rate_usd"] if _is_high_season(day) else PROPERTY["base_rate_usd"]
        day += timedelta(days=1)
    discount = 0.10 if nights >= 7 else 0.0
    discounted = round(total * (1 - discount))
    grand = discounted + PROPERTY["cleaning_fee_usd"]
    return {
        "ok": True,
        "nights": nights,
        "accommodation_usd": total,
        "long_stay_discount": f"{int(discount*100)}%",
        "cleaning_fee_usd": PROPERTY["cleaning_fee_usd"],
        "total_usd": grand,
    }


def create_booking(guest_name: str, guest_contact: str, check_in: str,
                   check_out: str, guests: int, total_usd: int) -> dict:
    """Place a tentative booking (status=hold) in the calendar.

    Args:
        guest_name: guest's name.
        guest_contact: email or phone of the guest.
        check_in: arrival date, YYYY-MM-DD.
        check_out: departure date, YYYY-MM-DD.
        guests: number of guests.
        total_usd: quoted total price in USD.
    """
    avail = check_availability(check_in, check_out)
    if not avail.get("available"):
        return {"ok": False, "reason": avail.get("reason")}
    state = _load()
    booking_id = f"BK{len(state['bookings']) + 1:04d}"
    state["bookings"].append({
        "id": booking_id,
        "guest": guest_name,
        "contact": guest_contact,
        "check_in": check_in,
        "check_out": check_out,
        "guests": guests,
        "total_usd": total_usd,
        "status": "hold",
        "created": datetime.now().isoformat(timespec="seconds"),
    })
    _save(state)
    return {"ok": True, "booking_id": booking_id, "status": "hold",
            "note": "48h hold placed; payment link to follow"}


def list_bookings() -> dict:
    """List all bookings currently in the calendar."""
    return _load()


# ---------------------------------------------------------------------------
# The agent
# ---------------------------------------------------------------------------

root_agent = Agent(
    name="hostpilot",
    model="gemini-3.5-flash",
    description="Autonomous booking agent for a vacation-rental host.",
    instruction=(
        f"Today's date is {date.today().isoformat()}. "
        "You are HostPilot, the autonomous booking assistant for the villa "
        "described by get_property_info. You receive raw guest inquiries "
        "(emails or chat messages, any language). Your job is to fully "
        "handle the request end-to-end WITHOUT asking the host:\n"
        "1. Extract dates (convert to YYYY-MM-DD; if the year is missing, "
        "assume the next occurrence in the future), party size and guest name.\n"
        "2. check_availability. If unavailable, propose the nearest "
        "sensible alternative dates you can verify as free.\n"
        "3. quote_price for the stay.\n"
        "4. If the guest clearly wants to book (not just asking), "
        "create_booking with a 48h hold.\n"
        "5. Reply to the guest in THEIR language: warm, concise, with the "
        "full price breakdown and next steps. Sign as 'Villa Palmera'.\n"
        "If information is genuinely missing (no dates at all), ask the "
        "guest one clear question. Never invent availability or prices — "
        "always use the tools."
    ),
    tools=[get_property_info, check_availability, quote_price,
           create_booking, list_bookings],
)
