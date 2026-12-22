"""Isolated demo ledger. Never connect this service to the banking database."""
import json
import os
import threading
import time
import urllib.request
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
PAGE = Path(__file__).with_name("index.html")
PAYEES = {"regular": "8000000001", "new": "8000000002"}


class Transfer(BaseModel):
    request: UUID
    dollars: int = Field(strict=True, ge=1, le=10000)
    payee: Literal["regular", "new"]
    device: Literal["known", "new"]


def investigate(tx, first):
    if tx.dollars <= 1000:
        return None, ["At or below the $1,000 review threshold."]
    score = 3
    reasons = ["+3 Transfer above $1,000"]
    if first:
        score += 3
        reasons.append("+3 First payment to this recipient")
    if tx.device == "new":
        score += 2
        reasons.append("+2 Unrecognized device")
    if tx.dollars >= 3000:
        score += 2
        reasons.append("+2 Amount at least $3,000")
    return score, reasons


def connect():
    import psycopg
    return psycopg.connect(dbname="simulator", options="-c role=lab_writer", connect_timeout=5)


@app.get("/lab/", response_class=HTMLResponse)
def home():
    return PAGE.read_text()


@app.get("/lab/health")
def health():
    with connect() as db:
        db.execute("SELECT 1 FROM cases LIMIT 1")
        return {"ok": bool(db.execute("SELECT 1 FROM pg_trigger WHERE tgname='vigil_account_lock_guard' AND tgenabled='O'").fetchone())}


def snapshot(db, account):
    rows = db.execute("SELECT result FROM cases WHERE account=%s ORDER BY id DESC LIMIT 30", (account,))
    cases = [row[0] for row in rows]
    count, total = db.execute("SELECT count(*),coalesce(sum(amount),0) FROM transactions WHERE from_acct=%s", (account,)).fetchone()
    locked = bool(db.execute("SELECT 1 FROM vigil_account_locks WHERE account_id=%s", (account,)).fetchone())
    reviews = {str(req): {"outcome": outcome, "at": timestamp.isoformat()} for req,outcome,timestamp in
               db.execute("SELECT request,outcome,recorded_at FROM reviews WHERE account=%s", (account,))}
    return dict(account=account, cases=cases, reviews=reviews, locked=locked, count=count, total=total//100)



class Review(BaseModel):
    request: UUID
    outcome: Literal["confirmed", "disputed"]


@app.post("/lab/review")
def review(item: Review, x_session: UUID = Header()):
    # Serialize with transfers. Only a current, unresolved case can authorize release.
    with connect() as db:
        row = db.execute("SELECT id FROM customers WHERE token=%s FOR UPDATE", (x_session,)).fetchone()
        if not row:
            raise HTTPException(404)
        account = str(row[0]).zfill(10)
        active = db.execute("""SELECT request FROM cases
            WHERE account=%s AND (result->>'score')::int>=7 ORDER BY id DESC LIMIT 1""",
            (account,)).fetchone()
        if not active or active[0] != item.request:
            raise HTTPException(409, "This case is no longer active.")
        inserted = db.execute("""INSERT INTO reviews(account, request, outcome) VALUES(%s,%s,%s)
            ON CONFLICT DO NOTHING RETURNING outcome""", (account,item.request,item.outcome)).fetchone()
        if not inserted:
            raise HTTPException(409, "Case already reviewed.")
        if item.outcome == "confirmed":
            db.execute("DELETE FROM vigil_account_locks WHERE account_id=%s", (account,))
        return snapshot(db, account)


@app.get("/lab/state")
def state(x_session: UUID = Header()):
    with connect() as db:
        row = db.execute("SELECT id FROM customers WHERE token=%s", (x_session,)).fetchone()
        return snapshot(db, str(row[0]).zfill(10)) if row else {}


@app.post("/lab/transfer")
def transfer(tx: Transfer, x_session: UUID = Header()):
    from psycopg.types.json import Jsonb
    import psycopg
    with connect() as db:
        row = db.execute("""INSERT INTO customers(token) VALUES(%s)
            ON CONFLICT(token) DO UPDATE SET token=excluded.token RETURNING id""", (x_session,)).fetchone()
        account = str(row[0]).zfill(10)
        if db.execute("SELECT 1 FROM cases WHERE account=%s AND request=%s", (account, tx.request)).fetchone():
            return snapshot(db, account)
        if db.execute("SELECT 1 FROM cases WHERE account=%s OFFSET 29", (account,)).fetchone():
            raise HTTPException(409, "Start a fresh account after 30 attempts.")
        recipient = PAYEES[tx.payee]
        first = tx.payee == "new" and not db.execute(
            "SELECT 1 FROM transactions WHERE from_acct=%s AND to_acct=%s", (account, recipient)).fetchone()
        receipt = None
        try:
            with db.transaction():
                receipt = db.execute("""INSERT INTO transactions(from_acct,to_acct,from_route,to_route,amount,timestamp)
                           VALUES(%s,%s,'883745000','883745000',%s,now()) RETURNING transaction_id""",
                           (account, recipient, tx.dollars*100)).fetchone()[0]
        except psycopg.errors.CheckViolation as exc:
            if exc.diag.message_primary != 'Sending account is locked by Vigil':
                raise
            score, reasons, decision = None, ["PostgreSQL rejected the insert before it posted."], "Blocked"
        else:
            score, reasons = investigate(tx, first)
            decision = "Posted"
            if score is not None and score >= 7:
                db.execute("INSERT INTO vigil_account_locks(account_id) VALUES(%s)", (account,))
                decision = "Posted · locked"
        result = dict(tx.model_dump(mode="json"), score=score, reasons=reasons, decision=decision, first=first, receipt=receipt,
                      at=db.execute("SELECT now()").fetchone()[0].isoformat())
        db.execute("INSERT INTO cases(account,request,result) VALUES(%s,%s,%s)", (account,tx.request,Jsonb(result)))
        return snapshot(db, account)


# Only eight possible combinations. No raw visitor input or session IDs leave this service.
cache = {}
guard = threading.Lock()


def opinion(signals):
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise ValueError("Model disabled")
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    prompt = ("Give a bank analyst one concrete verification step in under 30 words for a fictional transfer. "
              "Do not assert fraud or invent details. Signals: " + ", ".join(signals))
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=json.dumps({"contents":[{"parts":[{"text":prompt}]}]}).encode(),
        headers={"x-goog-api-key": key,"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=10) as response:
        return json.load(response)["candidates"][0]["content"]["parts"][-1]["text"].strip()[:350]


@app.get("/lab/advice")
def advice(request: UUID, x_session: UUID = Header()):
    with connect() as db:
        row = db.execute("""SELECT result FROM cases JOIN customers ON account=lpad(customers.id::text,10,'0')
                         WHERE token=%s AND request=%s""", (x_session,request)).fetchone()
    if not row or row[0]["score"] is None:
        raise HTTPException(404)
    signals = tuple(row[0]["reasons"])
    with guard:
        if signals in cache and cache[signals][0] > time.monotonic():
            return {"note": cache[signals][1], "cached": True}
        try:
            note = opinion(signals)
        except (OSError,ValueError,KeyError,IndexError,TypeError):
            note = None
        cache[signals] = (time.monotonic() + (3600 if note else 90),note)
        return {"note": note, "cached": False}
