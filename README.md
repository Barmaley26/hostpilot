# ⚡ HostPilot — the autonomous booking inbox for vacation-rental hosts

**All Things Agentic Hackathon · Taskmaster track · built on Gemini 3.5 + Google ADK + Google Cloud**

**Live demo:** https://hostpilot-406193234542.asia-southeast1.run.app

A guest inquiry arrives — an email or a chat message, in any language.
HostPilot handles it **end-to-end, autonomously**: parses the dates and party
size, checks the availability calendar, computes a seasonal price quote,
places a 48-hour hold in the calendar and writes the reply in the guest's own
language. The host only reviews outcomes.

## The messy multi-step chore it kills

A vacation-rental host on Phuket answers the same chain dozens of times a
week: *read the email → decode vague dates ("around Christmas", "на Новый
год") → check the calendar → do seasonal math with discounts → write a warm
reply → remember to hold the dates → follow up.* Every step is small; the
chain eats hours daily and one missed email is a lost $3,000+ booking.
This project comes from lived experience — the author hosts on Phuket.

## What the agent does autonomously

1. **Understands** free-form inquiries in any language (English, Russian, …),
   resolves relative/cross-year dates ("Dec 29 – Jan 5" → 2026→2027).
2. **Checks** real availability against the bookings store (Firestore).
3. **Quotes** with business rules: high/low season, long-stay discount,
   cleaning fee, min-stay and capacity validation.
4. **Acts**: places a 48h hold booking — a real state change, not just text.
5. **Replies** to the guest in their language with the full price breakdown,
   and asks exactly one clarifying question when dates are genuinely missing.

## Architecture

```
Guest inquiry (email/chat text)
        │
        ▼
┌─────────────────────────────  Cloud Run  ─────────────────────────────┐
│  FastAPI app (app/main.py)                                            │
│    │                                                                  │
│    ▼                                                                  │
│  Google ADK Agent  (app/agent.py, model: gemini-3.5-flash)            │
│    │  tool calls (function calling)                                   │
│    ├── get_property_info()      villa facts & rates                   │
│    ├── check_availability()     overlap check vs bookings             │
│    ├── quote_price()            seasonal pricing + discounts          │
│    ├── create_booking()         48h hold  ──►  Firestore              │
│    └── list_bookings()                        (persistent state)      │
└───────────────────────────────────────────────────────────────────────┘
        │
        ▼
Reply to guest (guest's language) + host inbox UI with full action log
```

- **Gemini 3.5 Flash** via Gemini API — reasoning, multilingual replies,
  function calling.
- **Google ADK 2.6** — agent definition, tool orchestration, session runtime.
- **Cloud Run** — serverless hosting of the whole app.
- **Firestore** (asia-southeast1) — persistent bookings across instances
  and restarts.

## Run locally

```bash
python -m venv venv && ./venv/bin/pip install -r requirements.txt
echo "GOOGLE_API_KEY=<your Gemini API key>" > .env
./venv/bin/uvicorn app.main:app --port 8077
# open http://localhost:8077
```

Without `HOSTPILOT_FIRESTORE=1` the app uses a local JSON file, so it runs
anywhere with just a Gemini API key.

## Deploy (exactly how the live demo was deployed)

```bash
gcloud run deploy hostpilot --source . --region asia-southeast1 \
  --allow-unauthenticated \
  --set-env-vars "GOOGLE_API_KEY=...,HOSTPILOT_FIRESTORE=1"
```

## What I learned

- ADK's plain-Python tools make the agent's "hands" trivially testable —
  the whole booking logic is deterministic code; the model only decides
  *when* to use it.
- The model has no clock: injecting today's date into the instruction fixed
  wrong-year parsing of "December 20" (it guessed 2024).
- Function-calling chains (info → availability → quote → booking) are
  reliable when each tool returns small, explicit dicts with `ok/reason`.
