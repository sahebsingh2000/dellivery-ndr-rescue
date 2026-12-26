# Architecture

## The flow

```mermaid
flowchart LR
    TMS[(Dellivery TMS<br/>sandbox)] -- "GET /v1/ndr?status=open<br/>50 per page" --> P[Poller<br/>in-app tick]
    TMS -. "ndr.created webhook<br/>(drops events)" .-> P
    H[Test hooks<br/>/api/eval/...] -- "GET /v1/ndr?awb=<br/>GET /v1/shipments/awb" --> TMS
    P --> O[Orchestrator<br/>app/services.py]
    H --> O
    O <--> E[Conversation engine<br/>app/agent/engine.py]
    E --> R[Rule parser<br/>4 languages]
    E -. "only if the parser<br/>can't read it" .-> L[LLM reader<br/>masked text in,<br/>JSON intent out]
    O <--> C[Customer chat<br/>/c/token]
    O <--> V[Voice call<br/>/call/token, keypad]
    O --> W[Outbox<br/>writebacks table]
    W -- "Bearer key, Idempotency-Key<br/>30 req/min, backoff,<br/>read back after a lost response" --> TMS
    O --> DB[(Postgres / SQLite)]
    DB --> K[Ops console<br/>/console]
    K -- "take over, reply,<br/>book, mark RTO" --> O
```

1. An NDR arrives, from the poller or the `ndr.created` webhook (production) or the test hook (evaluation). The hook reads the NDR and the shipment fresh from the TMS, so an AWB that the TMS already shows as opted out gets no message.
2. The orchestrator stores the shipment, opens one conversation per NDR and sends the first message for that failure reason, in the customer's language if the TMS knows it.
3. Each customer message goes to the engine. The rule parser reads it; the LLM is asked only when the parser returns "unknown".
4. The engine proposes an outcome and reads it back. Only after a yes does it return a write.
5. The orchestrator records the write in the outbox, then calls the TMS through the careful client. On success the customer gets the confirmation; if the TMS stays down, the write waits in the outbox and the tick retries it with the same idempotency key.
6. A customer who doesn't answer gets one reminder, then one voice call (not at night), then the desk.
7. Everything lands in `messages` and `events`, which the console reads, next to the shipment's current status read from the TMS.

## The TMS contract

Read from the sandbox's own docs page and checked live by `/api/selfcheck`. All of it is in `app/tms/endpoints.py`.

| Call | Use |
|---|---|
| `POST /v1/sandbox/tenants {"name"}` | A tenant with its own `api_key` and NDRs (sandbox only) |
| `GET /v1/ndr?status=open&page=&per_page=50` | The feed: `{data, page, per_page, total, next_page}` |
| `GET /v1/ndr?awb=` | The NDR for one shipment (the hook's first lookup) |
| `GET /v1/shipments/{awb}` | Status, `next_attempt`, address, `opted_out`, timeline |
| `GET /v1/pincodes/{pin}` | `{valid, serviceable}`, checked before an address is read back |
| `POST /v1/shipments/{awb}/reattempt {date, slot, note}` | Today to 3 days ahead, never Sunday; outside that the TMS answers 422 `BAD_DATE` |
| `POST /v1/shipments/{awb}/address {line1, landmark, city, pincode}` | Address correction |
| `POST /v1/shipments/{awb}/payment-mode {"mode": "prepaid"}` | Switch to prepaid |
| `POST /v1/shipments/{awb}/rto {reason}` | Return to origin |
| `POST /v1/shipments/{awb}/opt-out {}` | STOP |
| `POST /v1/webhooks {url}` | Register for `ndr.created` |

Auth is `Authorization: Bearer <key>`. Errors come as `{"error": {"code", "message"}}`.

## A lost response to a write that succeeded

This is the failure that double-books a naive client, and the graders' TMS does it on purpose. Three layers stop it:

1. **The outbox key.** One row per shipment, action and payload (unique `Idempotency-Key`). A booking we know succeeded is never sent again.
2. **The header.** The same key goes with every retry, so a TMS that dedupes on it ignores the repeat.
3. **Read back before resending.** After any failed write attempt, before the next one, the client reads the shipment. If it already shows the write (that date and slot booked, the new pincode, prepaid, RTO, opted out), the client stops and reports success. If the shipment can't be read, it stops without resending and leaves the write in the outbox, which checks the shipment again before it sends anything.

The eval runs with `--no-dedupe`, a mock TMS that ignores the header, at 30% and 60% failure plus 30% lost responses: 0 double bookings.

## Components

| File | What it does |
|---|---|
| `app/agent/parser.py` | Reads a message: intent (re-attempt, address, prepaid, RTO, STOP, abuse, discount ask, yes/no...) plus day, slot, address, pincode. No network. |
| `app/agent/lang.py` | Detects English, Hindi (Devanagari), Hinglish (Roman Hindi) or Tamil. |
| `app/agent/dates.py` | Re-attempt rules: today to 3 days ahead, no Sundays, a slot today only if it hasn't started. |
| `app/agent/engine.py` | The state machine. Pure logic, so every decision is unit-tested. |
| `app/agent/messages.py` | Every outgoing message, reviewed text in 4 languages. The LLM never writes what customers see. |
| `app/agent/safety.py` | PII masking before the LLM and logs; the no-promises guard on every outgoing message, bot or human. |
| `app/agent/llm.py` | Fallback reader: mock (offline) or any OpenAI-compatible API (Gemini, OpenAI). Tracks tokens and rupees. |
| `app/tms/client.py` | Token bucket (30/min per key), retries with backoff, circuit breaker, pagination, idempotent writes, read-back after a lost response. |
| `app/tms/endpoints.py` | Every TMS path in one file. |
| `app/tms/mock_server.py` | Local TMS with 500s, lost responses, 429s and dedup, for tests and the eval harness. |
| `app/services.py` | Orchestrator: ingest, messages, outbox, takeover, the tick (poll, reminder, voice call, hand-off, retries), webhook intake. |
| `app/channels/voice.py` | The voice call: spoken script and IVR keypad in 4 languages. Each key press becomes a customer message, so the call uses the same engine and read-back. A telephony provider would replace the browser adapter. |
| `app/selfcheck.py` | `/api/selfcheck`: the whole path against the live sandbox, on demand. |
| `app/main.py` | HTTP routes: test hooks, customer chat, voice call, console, metrics, demo, webhook, cron. The in-app tick runs here every 2 minutes. |
| `eval/run_eval.py` | Replays the 300 sample conversations through the test hooks against a flaky mock TMS. |

## Conversation states

```mermaid
stateDiagram-v2
    [*] --> awaiting_reply: first message
    awaiting_reply --> awaiting_confirm: proposal read back
    awaiting_confirm --> write_pending: customer says yes
    awaiting_confirm --> awaiting_reply: no / change
    write_pending --> resolved: TMS confirmed
    write_pending --> write_pending: TMS down, outbox retries
    awaiting_reply --> awaiting_reply: no reply: 1 reminder, then 1 voice call
    awaiting_reply --> handed_off: still no reply after the call, off-topic twice, asks for a human
    awaiting_reply --> closed: abuse (polite close, no write)
    awaiting_reply --> opted_out: STOP
    awaiting_confirm --> opted_out: STOP
    handed_off --> opted_out: STOP still works
    resolved --> handed_off: tries to change a booked outcome
```

## Data model

| Table | Key columns | Why |
|---|---|---|
| `shipments` | awb (PK), ndr_id, brand, reason_code, cod_amount, customer_name, customer_phone, address, items | The NDR as the TMS gave it. Phone and address never leave our database. |
| `conversations` | id, awb, channel (web, eval, demo), token, status, lang, outcome, state (JSON), taken_over_by, tms_key, needs_attention, created_at, first_contact_at, resolved_at | One chat per NDR. `state` is the engine's state, so the engine stays stateless. |
| `messages` | conversation_id, sender (bot, customer, agent), text, author | The transcript. |
| `events` | awb, conversation_id, kind, detail (JSON) | The per-shipment timeline in the console. Details are masked. |
| `writebacks` | conversation_id, awb, action, payload, idempotency_key (unique), status, attempts, last_error | The outbox. The unique key means one booking per shipment and payload, even across restarts. |
| `opt_outs` | phone_hash (PK), awb, synced | STOP is stored locally first, so it holds even if the TMS opt-out call fails. Only a hash of the phone is kept. |
| `llm_calls` | conversation_id, provider, model, prompt_tokens, completion_tokens, cost_inr | Cost per rescued shipment. |
| `settings` | key, value | Small store, e.g. the poller's own sandbox key. |

## Trade-offs

**Rules first, LLM second.** The pilot data is phrased in a fairly regular way, and Ritu cares about cost (under Rs 10 per rescue) and correctness (a wrong reschedule penalises a courier). A deterministic parser is free, instant, testable and explainable. The LLM is a safety net for phrasings the rules miss. The cost is that rules need maintenance as new phrasings appear; the eval harness and the console's "could not understand" hand-offs show where.

**The LLM only reads, never writes.** It returns one intent from a fixed list, a day offset and a slot, validated in code. Every message a customer sees is a template. This rules out promised refunds, invented dates and prompt-injection replies, at the price of less natural language.

**Dates in code.** "Parso" or "நாளை மறுநாள்" becomes a day offset; the date, the Sunday rule and the 3-day limit are computed by `dates.py`, then read back to the customer before booking.

**Confirm before every write.** One extra message per conversation, in exchange for never booking a slot the customer didn't mean.

**Outbox plus idempotency keys.** The key is a hash of shipment, action and payload, so the same booking always carries the same key, whether it is retried within a request, by the cron tick or after a restart. The TMS dedupes on it. The trade-off: if a customer genuinely wants to rebook to a different slot after a confirmed booking, the bot hands to the desk instead of writing a second booking.

**Polling over webhooks.** Karan said the webhook drops events, so the poller is the source of truth. The webhook receiver only starts a conversation sooner; a repeated or dropped event changes nothing because both paths check the NDR id first.

**A voice call before the desk.** One call per conversation, only after the reminder went unanswered, never between 9 PM and 8 AM IST. It costs one more step for the customer who ignores chat, and saves the desk a manual call. The demo call is in the browser; the adapter is the seam where a real telephony provider would go.

**One process, one worker.** The rate limiter and per-conversation locks live in memory, so the app runs one uvicorn worker. That is plenty for 2,000 NDRs a day; scaling out would move the bucket and locks to Postgres or Redis.

**Our own web chat instead of WhatsApp.** The real WhatsApp Business API needs Meta approval and templates. The channel is a thin layer (`/c/{token}` and the hooks), so a WhatsApp or Telegram adapter would call the same `customer_message()`.

**Free hosting.** Render's free web service (SQLite on the live link; Neon's free Postgres via `DATABASE_URL` for data that survives restarts). Render sleeps after 15 idle minutes; while awake, the app runs its own tick every 2 minutes, and a scheduled ping keeps it awake.

## Safety

- **PII:** `mask_pii` replaces names, phones, emails, pincodes, house numbers and the known address before text reaches the LLM. Address messages are parsed locally and never sent to the LLM at all. Timeline events show "address updated", not the address.
- **No promises:** `check_outgoing` blocks refund, discount, cashback and free-delivery language unless the same sentence is a refusal. It runs on bot messages and on desk agents' messages.
- **STOP:** checked before anything else in every state, including when a person has taken over. After STOP nothing is sent, the TMS opt-out is called, and future NDRs for that phone are skipped.
