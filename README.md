# Dellivery NDR Rescue

When a cash-on-delivery attempt fails (an NDR), this agent messages the customer on a WhatsApp-style chat in English, Hindi, Hinglish or Tamil, fixes what can be fixed (a new delivery slot, a corrected address, paying online), confirms it back, writes the outcome to the TMS without ever double-booking, and gives the NDR desk a console to watch, filter and take over any conversation.

Built for India AI Open Round 2 (Forward Deployed Engineer track). Discovery note: [docs/discovery.md](docs/discovery.md). Design: [ARCHITECTURE.md](ARCHITECTURE.md).

## Live demo

**Live link:** https://dellivery-ndr-rescue-9oia.onrender.com (Render free plan, Singapore). The free instance sleeps when idle, so the first request after a quiet spell can take about a minute. It runs on SQLite with the mock LLM, so demo data resets when the instance restarts.

- **Customer view:** open the home page, pick a failure reason and a language, and press **Start a demo chat**. Demo chats write to an in-process mock TMS, never the sandbox.
- **Ops console:** `/login`

| Test login | Role | Password |
|---|---|---|
| `ritu` | ops head | `demo-ritu` |
| `fatima` | desk agent | `demo-fatima` |

These are demo credentials for a sandbox build; set your own with `CONSOLE_USERS`.

## Test hooks (kept exactly as specified)

Enabled when `EVAL_HOOKS_ENABLED=true` (the default).

```
POST /api/eval/conversations
     {"awb": "...", "tms_api_key": "..."}
  -> {"conversation_id": "...", "messages": [{"text": "..."}]}

POST /api/eval/conversations/{id}/messages
     {"text": "..."}
  -> {"messages": [{"text": "..."}]}      # returned after any TMS write-back has finished
```

## Run locally

Python 3.11 or newer.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # defaults work offline: mock TMS, mock LLM, SQLite

# terminal 1: the mock TMS (random 500s and lost responses switched on)
uvicorn app.tms.mock_server:app --port 8001

# terminal 2: the app
set -a; source .env; set +a
uvicorn app.main:app --port 8000
```

Open http://localhost:8000. For the mock TMS, get a key with `curl -X POST localhost:8001/v1/sandbox/tenants`.

## Tests and eval

```bash
pytest -q                                   # 77 tests: parser, engine edge cases, TMS client under failure, HTTP hooks
python -m eval.run_eval                     # the 300 sample conversations, 10% TMS 500s, 10% lost responses
python -m eval.run_eval --fail-rate 0.6 --lost-rate 0.3
```

Latest eval (mock TMS, mock LLM):

| Measure | Result |
|---|---|
| Outcome accuracy, 300 sample conversations | 300/300 |
| End to end (outcome and the TMS writes are right) | 300/300 |
| By language | en 94/94, hi 69/69, hinglish 88/88, ta 49/49 |
| Double-booked re-attempts | 0, also at 60% TMS failure |
| LLM calls | 18 of 300 conversations (only messages the rules couldn't read) |
| Cost per rescued shipment | about Rs 0.0003 at gpt-4o-mini-class prices |

The harness checks writes, not just labels: one re-attempt with the right date and slot, the address fields exactly, never the pincode that had to be rejected, exactly one reminder for no-reply, and no write at all for abuse, off-topic or discount requests.

## Deploy (free)

1. Push this repo to GitHub (public).
2. On [Neon](https://neon.tech) create a free Postgres project and copy its connection string.
3. On [Render](https://render.com) choose **New > Blueprint** and pick the repo; `render.yaml` sets the build and start commands.
4. In the service's **Environment** tab set `DATABASE_URL` (Neon) and `TMS_BASE_URL` (the sandbox). For the LLM fallback set `LLM_PROVIDER=openai_compatible`, `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY`; leave `LLM_PROVIDER=mock` to run without a key.
5. The `tick` workflow pings `/healthz` every 10 minutes, which keeps the free instance awake. Add the repository secret `CRON_TOKEN` on GitHub (copy it from Render) and it also calls `/api/cron/tick`, which runs reminders, desk hand-offs and outbox retries. An optional `APP_URL` secret points it at another deployment.

All variables are listed in [.env.example](.env.example). No secret is committed; keys live only in the host's environment settings.

## Feature status

| Item | Status |
|---|---|
| M1 Discovery note | Done: `docs/discovery.md` |
| M2 TMS integration | Done against the mock TMS: token bucket at 30 requests/min per key, retries with exponential backoff and jitter, honours 429 Retry-After, circuit breaker, pagination, `Idempotency-Key` on every write, outbox retries. Endpoint paths are in `app/tms/endpoints.py` and follow the kick-off call; they need checking against the sandbox docs, which were not reachable while building. |
| M3 Conversation agent | Done: opens by failure reason; English, Hindi (Devanagari), Hinglish, Tamil; structured outcomes; reads back before writing; one reminder then hand-off; polite close on refusal or abuse; one steer back for off-topic |
| M4 Write-back and timeline | Done: re-attempt, address update (pincode checked first), prepaid switch, RTO, opt-out; per-shipment timeline in the console |
| M5 Ops console | Done: filters (status, brand, reason, language, outcome, channel, needs desk), AWB search, conversation view, take over and hand back, desk can book or mark RTO, metrics (contacted, replied, rescued %, median time to resolve, LLM cost per rescue, by brand) |
| M6 Safety | Done: PII masked before the LLM and in logs and events; no-promises guard on bot and desk messages; STOP checked first in every state, written to the TMS and stored locally |
| G1 Eval harness | Done: `eval/run_eval.py`, outcome accuracy and rupee cost per rescued shipment |
| G2 Per-brand config | Done: `app/brands.json`, allowed actions, languages, desk contact, tone |
| Bonus: pincode serviceability | Done: checked with the TMS before an address is read back |
| Bonus: replies in Tamil or Hindi script | Done: all templates in both scripts |
| Bonus: outbound voice call | Not built |

Known limits: re-attempt requests on a Sunday are moved to Monday and read back, so the customer agrees to the new day. Changing an outcome after it was written goes to the desk rather than rebooking. The Hindi and Tamil templates should be reviewed by native speakers before real customers see them.

## AI usage log

I used Claude (Anthropic) as a pair programmer for this build: it wrote most of the code, tests and docs from the brief, and I steered, reviewed and tested it.

| Day | What Claude did | Design choices made |
|---|---|---|
| 21 Dec | Read the client brief, kick-off transcript and the 300 conversations; drafted the discovery note; wrote the parser, reply templates, engine, TMS client, mock TMS, database, console, eval harness and the first 75 tests | Rules first with an LLM fallback; confirm before every write; dates computed in code; polling over webhooks; outbox with idempotency keys; FastAPI with server-rendered pages |
| 22 Dec | Deploy config (requirements, `.env.example`, Render blueprint) and the in-process demo TMS | Demo chats never touch the shared sandbox |
| 24 Dec | README, ARCHITECTURE, eval runs at higher failure rates | |
| 25 Dec | Feed-scan fallback for the AWB lookup; queued bookings whose slot has passed go to the desk instead of the TMS; 2 more tests | Never send a stale booking to a courier |

My own review and checks: _(to fill in before submitting: which modules I read line by line, what I changed, and the incognito check of the live link)_

How the AI was kept honest: every behaviour that matters (no double booking, rejected pincodes never written, STOP in every state, no promises in any template) has a test, and the eval harness checks what actually reached the TMS, not only the predicted label. Inside the product, the LLM is an optional fallback that only classifies masked text into a fixed set of intents; all customer-facing text is templated.
