# Discovery note: Dellivery NDR Rescue pilot

Sources: Ritu Malhotra's client brief, the kick-off call (Ritu, Karan from TMS, Fatima from the NDR desk), 2,000 sample NDR events and 300 sample conversations.

## Users

| Who | What they need from this system |
|---|---|
| **Customer** (COD buyer whose delivery failed) | A short chat in their own language (English, Hindi script, Hinglish, Tamil) that fixes the problem in one or two replies. Never spammed, never misled. |
| **NDR desk agent** (Fatima's team of 40, Gurugram) | One screen with every conversation, filters, and the ability to take over a chat and reply by hand. Gets the cases the bot can't close (no reply, abuse, edge cases). |
| **Ops head** (Ritu) | Rescue rate, time to resolve, RTO trend, and rupee cost per rescued shipment, so she can tell finance and the brands a story. |
| **TMS team** (Karan) | A client that does not hurt their fragile sandbox: respects 30 requests/min, backs off on 500s, never double-books a re-attempt. |
| **Brands** (Wakefit, boAt, Plum, ...) | No promises of refunds, discounts or free delivery made in their name; their own tone and allowed actions. |

## Today's process

1. Courier fails the first attempt and marks an NDR in the TMS (reason code + free-text remark).
2. The desk exports NDRs to a spreadsheet and phones customers by hand.
3. They reach about 35%, usually after the courier has already marked the shipment for return.
4. Outcomes are typed back into the TMS manually, if at all.

Pain points: slow (hours, not minutes), one language per agent, no record of what was said, re-attempts sometimes double-booked by retrying vendors, desk staff offering discounts that brands later bill back.

## What the data shows

- 2,000 NDRs, all COD. Reasons: customer not reachable 38%, address issue 23%, future delivery requested 14%, refused 13%, COD not ready 12%.
- Preferred language is missing for 31% of customers, so the agent must detect the language from the first reply, not trust the TMS field.
- In the 300 sample chats: 32% re-attempt, 18% address update, 10% switch to prepaid, 9% RTO, 7% no reply, 7% abuse, 6% off-topic, 6% asking for a discount or refund, 5% STOP.
- 11 address cases give a wrong pincode first and correct it in the next message. The first pincode must be rejected before anything is written.
- The reason code is a hint, not the answer: an `ADDRESS_ISSUE` customer may simply say STOP, and a `CUSTOMER_REFUSED` customer may ask for a discount.

## Success metrics

Pilot targets from the brief (4 weeks): RTO rate on pilot brands from 31% to under 24%, re-attempt success above 70%, median time to resolve under 2 hours.

What the system measures itself, per brand and per day:

| Metric | Definition |
|---|---|
| Contact rate | NDRs with a first message sent within 30 minutes of `attempted_at` |
| Reply rate | Conversations where the customer replied at least once |
| Rescue rate | Conversations ending in re-attempt, address update or prepaid, confirmed by the customer and written to the TMS |
| Time to resolve | NDR received to TMS write confirmed (median, p90) |
| Write-back integrity | Duplicate re-attempts in the TMS (target: zero) |
| Outcome accuracy | Agent outcome vs gold label on the 300 sample chats |
| Cost per rescue | LLM spend in rupees divided by rescued shipments (Ritu's limit: under INR 10) |
| Safety | Messages sent after STOP (target: zero); promises of refunds or discounts (target: zero) |

Re-attempt success (did the second delivery go through) and the RTO rate come from the TMS after the courier's next run, so the console shows them as lagging metrics.

## Scope

In scope for the 5-day pilot:

- Poll the TMS NDR feed (the webhook drops events, per Karan) and start a chat for every new NDR.
- A WhatsApp-style web chat as the customer channel.
- Five outcomes the agent can close: re-attempt (today to 3 days ahead, no Sundays, morning/afternoon/evening), address update (house number, landmark, serviceable pincode), switch to prepaid (the TMS sends the payment link), RTO when the customer insists they don't want it, opt-out on STOP.
- Confirm back before every write. One reminder if there's no reply, then one automated voice call (keypad answers, same read-back), then hand to the desk.
- Ops console with filters, conversation view, human takeover and metrics.
- Per-brand config: tone, allowed actions, languages.

Out of scope (and why):

- Real WhatsApp Business API: needs Meta business verification and approved templates, weeks not days. The channel sits behind an adapter so it can be swapped in.
- Refunds, discounts, free delivery, order cancellation before dispatch: brands forbid them; the agent hands these to the desk.
- Changing the delivery to a different city, or the item or quantity: not an NDR fix.
- Proving who ordered ("my brother ordered it"): if the customer insists, mark RTO, per Ritu.

## Risks and how the design handles them

| Risk | Mitigation |
|---|---|
| Double-booked re-attempt after a retried write whose response was lost | Every write sends a deterministic `Idempotency-Key` (shipment + action + payload hash), and the client reads the shipment back before any retry; if it can't read it, it doesn't resend |
| TMS rate limit (30/min) and 500s | One shared token bucket per API key, exponential backoff with jitter, a circuit breaker so a dead sandbox doesn't get hammered |
| Webhook drops events | Polling is the source of truth; the webhook only starts a conversation sooner, and both paths skip an NDR already seen |
| Customer data in third-party AI logs (legal) | Names, phone numbers, addresses and pincodes are masked before any text reaches the LLM and in application logs |
| Agent promises a refund or discount | Outgoing messages pass a guard that blocks promise language; discount requests get a fixed, polite "I can't offer that" plus the real options |
| Messaging after STOP | Opt-out is checked before every send, written to the TMS opt-out endpoint, and stored locally even if the TMS is down |
| Wrong reschedule (wrong day or slot) | Dates are computed by code, not by the LLM; the agent repeats the exact date and slot back and only writes after a yes |
| LLM cost above INR 10 per rescue | Deterministic parsing handles the common phrasings; the LLM is only called for messages the parser can't read |
| Abuse and off-topic chat | Close politely with the desk contact, no write-back; off-topic gets one steer back to the delivery |
