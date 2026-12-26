"""HTTP routes: test hooks, customer chat, ops console and the cron tick.

Run locally:  uvicorn app.main:app --reload
"""
import logging
from contextlib import asynccontextmanager
import random
import secrets
import statistics
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from sqlalchemy import func, select
from starlette.middleware.sessions import SessionMiddleware

from . import config, services
from .agent.dates import IST
from .agent.safety import mask_phone
from .db import Conversation, Event, LLMCall, Message, SessionLocal, Shipment, WriteBack, init_db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

BASE = Path(__file__).parent
@asynccontextmanager
async def lifespan(_app):
    init_db()
    yield


app = FastAPI(title="Dellivery NDR Rescue", lifespan=lifespan)
app.add_middleware(SessionMiddleware, secret_key=config.SESSION_SECRET, same_site="lax", https_only=False)
app.mount("/static", StaticFiles(directory=BASE / "web" / "static"), name="static")
templates = Jinja2Templates(directory=BASE / "web" / "templates")
templates.env.filters["ist"] = lambda d: d.astimezone(IST).strftime("%d %b, %I:%M %p") if d else ""
templates.env.filters["mask_phone"] = mask_phone

DATA = BASE.parent / "data" / "ndr_events.jsonl"


@app.get("/healthz")
def healthz():
    return {"ok": True}


# ============================================================ test hooks (kept exactly)

class EvalStart(BaseModel):
    awb: str
    tms_api_key: str


class EvalMessage(BaseModel):
    text: str


def _eval_enabled():
    if not config.EVAL_HOOKS_ENABLED:
        raise HTTPException(404, "Not found")


@app.post("/api/eval/conversations", dependencies=[Depends(_eval_enabled)])
def eval_start(body: EvalStart):
    try:
        conv_id, sent = services.eval_start(body.awb, body.tms_api_key)
    except services.TMSError as e:
        raise HTTPException(502, f"TMS error: {e.kind} {e.status}")
    return {"conversation_id": conv_id, "messages": [{"text": t} for t in sent]}


@app.post("/api/eval/conversations/{conversation_id}/messages", dependencies=[Depends(_eval_enabled)])
def eval_message(conversation_id: str, body: EvalMessage):
    try:
        sent = services.customer_message(conversation_id, body.text)
    except KeyError:
        raise HTTPException(404, "conversation not found")
    return {"messages": [{"text": t} for t in sent]}


# ============================================================ cron

@app.api_route("/api/cron/tick", methods=["GET", "POST"])
def cron_tick(request: Request):
    if config.CRON_TOKEN and request.query_params.get("token") != config.CRON_TOKEN:
        raise HTTPException(403, "bad token")
    return services.tick()


@app.get("/api/selfcheck")
def selfcheck(request: Request):
    """Live smoke test against the TMS sandbox with a throwaway tenant (see app/selfcheck.py)."""
    if not config.CRON_TOKEN or request.query_params.get("token") != config.CRON_TOKEN:
        raise HTTPException(403, "bad token")
    from .selfcheck import run
    return run()


# ============================================================ customer chat (the WhatsApp-style channel)

def _conv_by_token(db, token: str) -> Conversation:
    conv = db.scalars(select(Conversation).where(Conversation.token == token)).first()
    if not conv:
        raise HTTPException(404, "Chat not found")
    return conv


@app.get("/c/{token}", response_class=HTMLResponse)
def chat_page(request: Request, token: str):
    with SessionLocal() as db:
        conv = _conv_by_token(db, token)
        ship = db.get(Shipment, conv.awb)
        return templates.TemplateResponse(request, "chat.html", {"conv": conv, "ship": ship})


@app.get("/c/{token}/messages")
def chat_messages(token: str, after: int = 0):
    with SessionLocal() as db:
        conv = _conv_by_token(db, token)
        msgs = db.scalars(select(Message).where(Message.conversation_id == conv.id, Message.id > after)
                          .order_by(Message.id)).all()
        return {"status": conv.status, "messages": [
            {"id": m.id, "sender": m.sender, "text": m.text,
             "at": m.created_at.astimezone(IST).strftime("%I:%M %p") if m.created_at else ""} for m in msgs]}


@app.post("/c/{token}/messages")
def chat_send(token: str, body: EvalMessage):
    with SessionLocal() as db:
        conv = _conv_by_token(db, token)
    services.customer_message(conv.id, body.text)
    return {"ok": True}


# ============================================================ demo: start a chat from a sample NDR

def _sample_ndrs() -> list[dict]:
    import json
    return [json.loads(line) for line in DATA.read_text().splitlines() if line.strip()] if DATA.exists() else []


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse(request, "home.html", {"reasons": [
        "CUSTOMER_NOT_REACHABLE", "ADDRESS_ISSUE", "FUTURE_DELIVERY_REQUESTED", "CUSTOMER_REFUSED", "COD_NOT_READY"],
        "langs": ["en", "hi", "hinglish", "ta"]})


@app.post("/demo/start")
def demo_start(reason: str = Form("CUSTOMER_NOT_REACHABLE"), lang: str = Form("en")):
    """Start a demo conversation from a sample NDR. Its writes go to an in-process
    mock TMS, never the sandbox. The sample's phone number is replaced."""
    pool = [n for n in _sample_ndrs() if n["reason_code"] == reason] or _sample_ndrs()
    if not pool:
        raise HTTPException(500, "no sample data")
    ndr = dict(random.choice(pool))
    ndr["ndr_id"] = f"DEMO-{secrets.token_hex(4)}"
    ndr["customer"] = {**ndr["customer"], "phone": "90000" + str(random.randint(10000, 99999)),
                       "preferred_language": None if lang == "auto" else lang}
    conv, _ = services.ingest_ndr(ndr, channel="demo", tms_key=services.DEMO_KEY)
    return RedirectResponse(f"/c/{conv.token}", status_code=303)


# ============================================================ ops console

def current_user(request: Request) -> dict | None:
    u = request.session.get("user")
    users = config.console_users()
    return {"name": u, **users[u]} if u in users else None


def require_user(request: Request) -> dict:
    u = current_user(request)
    if not u:
        raise HTTPException(303, headers={"Location": "/login"})
    return u


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html", {"error": None})


@app.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...)):
    u = config.console_users().get(username)
    if not u or not secrets.compare_digest(u["password"], password):
        return templates.TemplateResponse(request, "login.html", {"error": "Wrong username or password"}, status_code=401)
    request.session["user"] = username
    return RedirectResponse("/console", status_code=303)


@app.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


FILTERS = ("status", "brand", "reason_code", "lang", "outcome", "channel")


@app.get("/console", response_class=HTMLResponse)
def console(request: Request, user: dict = Depends(require_user)):
    q = select(Conversation)
    active = {}
    for f in FILTERS:
        v = request.query_params.get(f)
        if v:
            q = q.where(getattr(Conversation, f) == v)
            active[f] = v
    if request.query_params.get("attention") == "1":
        q = q.where(Conversation.needs_attention.is_(True))
        active["attention"] = "1"
    search = request.query_params.get("q", "").strip()
    if search:
        q = q.where(Conversation.awb.ilike(f"%{search}%"))
    with SessionLocal() as db:
        rows = db.scalars(q.order_by(Conversation.updated_at.desc()).limit(200)).all()
        options = {f: sorted(x for x in db.scalars(select(getattr(Conversation, f)).distinct()).all() if x)
                   for f in FILTERS}
        m = compute_metrics(db)
    return templates.TemplateResponse(request, "console.html", {
        "user": user, "rows": rows, "options": options, "active": active, "q": search, "m": m})


@app.get("/console/c/{conv_id}", response_class=HTMLResponse)
def console_conv(request: Request, conv_id: str, user: dict = Depends(require_user)):
    with SessionLocal() as db:
        conv = db.get(Conversation, conv_id)
        if not conv:
            raise HTTPException(404)
        ship = db.get(Shipment, conv.awb)
        msgs = db.scalars(select(Message).where(Message.conversation_id == conv_id).order_by(Message.id)).all()
        events = db.scalars(select(Event).where(Event.awb == conv.awb).order_by(Event.id)).all()
        writes = db.scalars(select(WriteBack).where(WriteBack.awb == conv.awb).order_by(WriteBack.id)).all()
    return templates.TemplateResponse(request, "conversation.html", {
        "user": user, "conv": conv, "ship": ship, "msgs": msgs, "events": events, "writes": writes,
        "error": request.query_params.get("error"), "public_base": config.PUBLIC_BASE_URL})


@app.post("/console/c/{conv_id}/takeover")
def console_takeover(conv_id: str, user: dict = Depends(require_user)):
    services.take_over(conv_id, user["name"])
    return RedirectResponse(f"/console/c/{conv_id}", status_code=303)


@app.post("/console/c/{conv_id}/release")
def console_release(conv_id: str, user: dict = Depends(require_user)):
    services.release(conv_id, user["name"])
    return RedirectResponse(f"/console/c/{conv_id}", status_code=303)


@app.post("/console/c/{conv_id}/send")
def console_send(conv_id: str, text: str = Form(...), user: dict = Depends(require_user)):
    ok, why = services.agent_message(conv_id, user["name"], text.strip())
    suffix = "" if ok else "?error=" + (why or "blocked")
    return RedirectResponse(f"/console/c/{conv_id}{suffix}", status_code=303)


@app.post("/console/c/{conv_id}/resolve")
def console_resolve(conv_id: str, action: str = Form(...), date: str = Form(""), slot: str = Form(""),
                    user: dict = Depends(require_user)):
    if action not in ("reattempt", "rto"):
        raise HTTPException(400)
    payload = {"date": date, "slot": slot} if action == "reattempt" else {}
    result = services.agent_resolve(conv_id, user["name"], action, payload)
    suffix = "" if result == "ok" else f"?error=TMS answered {result}"
    return RedirectResponse(f"/console/c/{conv_id}{suffix}", status_code=303)


@app.get("/console/metrics", response_class=HTMLResponse)
def metrics_page(request: Request, user: dict = Depends(require_user)):
    with SessionLocal() as db:
        m = compute_metrics(db, by_brand=True)
    return templates.TemplateResponse(request, "metrics.html", {"user": user, "m": m})


@app.get("/api/metrics")
def metrics_api(user: dict = Depends(require_user)):
    with SessionLocal() as db:
        return compute_metrics(db, by_brand=True)


RESCUED = ("reattempt", "address_update", "prepaid")


def compute_metrics(db, by_brand: bool = False) -> dict:
    convs = db.scalars(select(Conversation).where(Conversation.channel != "eval")).all()
    n = len(convs)
    contacted = sum(1 for c in convs if c.first_contact_at)
    replied = sum(1 for c in convs if c.last_customer_at)
    resolved = [c for c in convs if c.status == "resolved"]
    rescued = [c for c in resolved if c.outcome in RESCUED]
    times = sorted((c.resolved_at - c.created_at).total_seconds() / 60 for c in resolved
                   if c.resolved_at and c.created_at)
    cost = db.scalar(select(func.coalesce(func.sum(LLMCall.cost_inr), 0.0))) or 0.0
    llm_calls = db.scalar(select(func.count(LLMCall.id))) or 0
    dup_guarded = db.scalar(select(func.count(WriteBack.id)).where(WriteBack.attempts > 1)) or 0
    pending = db.scalar(select(func.count(WriteBack.id)).where(WriteBack.status == "pending")) or 0
    out = {
        "conversations": n,
        "contacted": contacted,
        "replied": replied,
        "reply_rate": round(100 * replied / n, 1) if n else 0,
        "resolved": len(resolved),
        "rescued": len(rescued),
        "rescue_rate": round(100 * len(rescued) / n, 1) if n else 0,
        "outcomes": dict(Counter(c.outcome or c.status for c in convs)),
        "median_minutes_to_resolve": round(statistics.median(times), 1) if times else None,
        "llm_calls": llm_calls,
        "llm_cost_inr": round(cost, 4),
        "cost_per_rescue_inr": round(cost / len(rescued), 4) if rescued else None,
        "writes_retried": dup_guarded,
        "writes_pending": pending,
        "needs_attention": sum(1 for c in convs if c.needs_attention),
    }
    if by_brand:
        b = {}
        for c in convs:
            x = b.setdefault(c.brand or "?", {"conversations": 0, "rescued": 0, "rto": 0, "opt_out": 0})
            x["conversations"] += 1
            x["rescued"] += c.status == "resolved" and c.outcome in RESCUED
            x["rto"] += c.outcome == "rto"
            x["opt_out"] += c.outcome == "opt_out"
        out["by_brand"] = b
    return out


@app.exception_handler(HTTPException)
async def redirects(request: Request, exc: HTTPException):
    if exc.status_code == 303 and exc.headers and "Location" in exc.headers:
        return RedirectResponse(exc.headers["Location"], status_code=303)
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
