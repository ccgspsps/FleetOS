import os
import random
from contextlib import closing
import psycopg2
from psycopg2.extras import RealDictCursor, execute_values
from fastapi import FastAPI, HTTPException
import asyncio
import math
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from fastapi import WebSocket, WebSocketDisconnect, Query
import json
import intelligence as ai, operations as ops


def connect():
    return psycopg2.connect(os.environ["DATABASE_URL"], cursor_factory=RealDictCursor)


def seed():
    rng = random.Random(42)
    cities = [
        ("Phoenix", 33.46, -112.07),
        ("Mesa", 33.42, -111.83),
        ("Tempe", 33.39, -111.94),
        ("Scottsdale", 33.54, -111.92),
        ("Glendale", 33.55, -112.19),
        ("Chandler", 33.31, -111.84),
        ("Peoria", 33.62, -112.26),
        ("Gilbert", 33.33, -111.74),
        ("Goodyear", 33.44, -112.36),
    ]
    rows = []
    for i in range(1, 1001):
        city, lat, lon = rng.choice(cities)
        status = rng.choices(
            ["Driving", "Charging", "Parked", "Offline"], [58, 18, 20, 4]
        )[0]
        rows.append(
            (
                f"EV-{i:04}",
                rng.choice(["Model Y", "Model 3", "Model S", "Model X"]),
                city,
                round(rng.gauss(lat, 0.036), 5),
                round(rng.gauss(lon, 0.048), 5),
                status,
                rng.randint(8, 100),
                rng.randint(5, 70) if status == "Driving" else 0,
            )
        )
    with closing(connect()) as db, db, db.cursor() as cur:
        cur.execute(
            """CREATE TABLE IF NOT EXISTS vehicles (
          id text PRIMARY KEY, model text NOT NULL, city text NOT NULL,
          lat double precision NOT NULL, lon double precision NOT NULL,
          status text NOT NULL, battery int NOT NULL CHECK (battery BETWEEN 0 AND 100),
          speed int NOT NULL CHECK (speed >= 0))"""
        )
        execute_values(
            cur, "INSERT INTO vehicles VALUES %s ON CONFLICT (id) DO NOTHING", rows
        )


def initialize():
    seed()
    with closing(connect()) as db, db, db.cursor() as cur:
        ai.schema(cur)
        cur.execute(
            """CREATE TABLE IF NOT EXISTS telemetry(
        vehicle_id text REFERENCES vehicles(id), sampled_at timestamptz NOT NULL,
        data jsonb NOT NULL, PRIMARY KEY(vehicle_id,sampled_at));
        CREATE INDEX IF NOT EXISTS telemetry_time ON telemetry(sampled_at);
        CREATE TABLE IF NOT EXISTS paused(vehicle_id text PRIMARY KEY REFERENCES vehicles(id),
        until_time timestamptz NOT NULL);
        SELECT v.*, t.data FROM vehicles v LEFT JOIN LATERAL
        (SELECT data FROM telemetry WHERE vehicle_id=v.id ORDER BY sampled_at DESC LIMIT 1) t ON true ORDER BY id"""
        )
        return [
            dict(row["data"] or {k: v for k, v in row.items() if k != "data"})
            for row in cur.fetchall()
        ]


def advance(v, now):
    moving = v["status"] == "Driving"
    if v["status"] == "Offline":
        v["status"] = "Parked"
    if v["battery"] <= 5:
        v["status"] = "Charging"
    elif v["battery"] >= 98 and v["status"] == "Charging":
        v["status"] = "Driving"
    elif random.random() < 0.005:
        v["status"] = "Parked" if moving else "Driving"
    moving = v["status"] == "Driving"
    v["speed"] = max(8, min(70, v["speed"] + random.randint(-6, 7))) if moving else 0
    v["battery"] = round(
        min(
            100,
            v["battery"] + (0.16 if v["status"] == "Charging" else -v["speed"] / 2160),
        ),
        3,
    )
    angle = now.timestamp() / 85 + int(v["id"][3:])
    distance = v["speed"] * 5 / 3600 / 69
    v.update(
        lat=round(v["lat"] + distance * math.sin(angle), 6),
        lon=round(v["lon"] + distance * math.cos(angle) / 0.835, 6),
        timestamp=now.isoformat(),
        connectivity="Online",
        battery_temp=round(
            v.get("battery_temp", 30) * 0.93
            + 0.07 * (28 + v["speed"] * 0.18)
            + random.uniform(-0.35, 0.35),
            2,
        ),
        motor_temp=round(
            v.get("motor_temp", 44) * 0.9
            + 0.1 * (29 + v["speed"] * 0.95)
            + random.uniform(-0.6, 0.6),
            2,
        ),
        tire_psi=round(41 + math.sin(angle), 1),
        ac=moving and math.cos(angle) > -0.7,
        windows="Open" if not moving and math.sin(angle) > 0.8 else "Closed",
        software="2026.12." + str(int(v["id"][3:]) % 3 + 1),
    )


def tick(previous):
    now = datetime.now(timezone.utc)
    current = []
    samples = []
    with closing(connect()) as db, db, db.cursor() as cur:
        cur.execute("SELECT vehicle_id FROM paused WHERE until_time>now()")
        paused = {r["vehicle_id"] for r in cur.fetchall()}
        for old in previous:
            v = old.copy()
            if v["id"] in paused and "timestamp" in v:
                if (now - datetime.fromisoformat(v["timestamp"])).total_seconds() >= 12:
                    v.update(status="Offline", connectivity="Offline", speed=0)
            else:
                if v.get("label") == ai.faults[0]:
                    v["battery_temp"] = 35
                advance(v, now)
            current.append(v)
        ai.detect(cur, current, previous, now)
        ops.advance_jobs(cur)
        for v in current:
            if v["timestamp"] == now.isoformat():
                samples.append((v["id"], now, json.dumps(v)))
        execute_values(cur, "INSERT INTO telemetry VALUES %s", samples, page_size=500)
        cur.execute(
            "DELETE FROM telemetry WHERE sampled_at < now()-%s*interval '1 minute'",
            (int(os.getenv("RETENTION", 30)),),
        )
    return current, now.isoformat()


async def simulate(app):
    loop = asyncio.get_running_loop()
    while True:
        start = loop.time()
        try:
            app.state.rows, app.state.time = await asyncio.to_thread(
                tick, app.state.rows
            )
            async with app.state.changed:
                app.state.changed.notify_all()
        except Exception:
            logging.exception("Telemetry transaction failed")
        await asyncio.sleep(max(0.1, 5 - (loop.time() - start)))


@asynccontextmanager
async def lifespan(app):
    app.state.changed = asyncio.Condition()
    app.state.rows, app.state.time = tick(initialize())

    async def start():
        await asyncio.sleep(5)
        await simulate(app)

    task = asyncio.create_task(start())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


app = FastAPI(title="FleetOS", lifespan=lifespan)


@app.get("/vehicles")
async def vehicles():
    return app.state.rows


@app.get("/vehicles/{vehicle_id}")
async def vehicle(vehicle_id: str):
    for v in app.state.rows:
        if v["id"] == vehicle_id:
            return v
    raise HTTPException(404, "Unknown vehicle")


@app.get("/vehicles/{vehicle_id}/history")
def history(vehicle_id: str, limit: int = Query(60, ge=1, le=360)):
    with closing(connect()) as db, db.cursor() as cur:
        cur.execute(
            "SELECT data FROM telemetry WHERE vehicle_id=%s ORDER BY sampled_at DESC LIMIT %s",
            (vehicle_id, limit),
        )
        return [r["data"] for r in cur.fetchall()][::-1]


@app.websocket("/stream")
async def stream(ws: WebSocket, vehicle_id: str = ""):
    from urllib.parse import urlparse

    origin = ws.headers.get("origin")
    if origin and urlparse(origin).hostname not in (
        ws.url.hostname,
        "localhost",
        "127.0.0.1",
        os.getenv("RAILWAY_PUBLIC_DOMAIN"),
    ):
        await ws.close(code=1008)
        return
    await ws.accept()
    last = None
    try:
        while True:
            async with app.state.changed:
                await app.state.changed.wait_for(lambda: last != app.state.time)
                last = app.state.time
                rows = app.state.rows
            await ws.send_json(
                {
                    "timestamp": last,
                    "vehicles": (
                        [v for v in rows if v["id"] == vehicle_id]
                        if vehicle_id
                        else rows
                    ),
                }
            )
    except (WebSocketDisconnect, RuntimeError):
        pass


if __name__ == "__main__":
    seed()

from fastapi import Header, Request
from fastapi.responses import JSONResponse
from collections import Counter
import time
from fastapi.staticfiles import StaticFiles

window = 0
counts = Counter()


@app.middleware("http")
async def throttle(req: Request, next_call):
    global window
    if req.method == "GET" and req.url.path.endswith("/vehicles"):
        minute = int(time.monotonic() // 60)
        if minute != window:
            window = minute
            counts.clear()
        counts["reads"] += 1
        if counts["reads"] > 180:
            return JSONResponse({"detail": "Read limit reached"}, 429)
    if req.method == "POST":
        minute = int(time.monotonic() // 60)
        if minute != window:
            window = minute
            counts.clear()
        group = req.url.path
        if group in ("/ask", "/session", "/operations"):
            if not req.headers.get("content-type", "").startswith("application/json"):
                return JSONResponse({"detail": "JSON only"}, 415)
            if (
                not req.headers.get("content-length", "").isdigit()
                or int(req.headers["content-length"]) > 2048
            ):
                return JSONResponse({"detail": "Request too large"}, 413)
            counts[group] += 1
            if counts[group] > ({"/ask": 20, "/session": 40, "/operations": 60}[group]):
                return JSONResponse(
                    {"detail": "Demo limit reached. Retry next minute."}, 429
                )
    return await next_call(req)


@app.get("/alerts")
def alerts(vehicle: str = Query(None, pattern="^EV-[0-9]{4}$")):
    with closing(connect()) as db, db.cursor() as c:
        return ai.incidents(c, vehicle)


@app.post("/ask")
def ask(q: ai.Question):
    with closing(connect()) as db, db.cursor() as c:
        db.set_session(readonly=True)
        c.execute("SET LOCAL statement_timeout='2s'")
        return ai.answer(c, app.state.rows, q.text)


@app.post("/session")
def session():
    with closing(connect()) as db, db, db.cursor() as c:
        return {"token": ops.create(c)}


@app.get("/operations")
def read_ops(x_session: str = Header("")):
    with closing(connect()) as db, db.cursor() as c:
        return ops.state(c, x_session, app.state.rows)


@app.post("/operations")
def write_ops(action: ops.Action, x_session: str = Header("")):
    with closing(connect()) as db, db, db.cursor() as c:
        return ops.state(c, x_session, app.state.rows, action)


@app.get("/health")
async def health():
    return {
        "vehicles": len(app.state.rows),
        "sample": app.state.time,
        "openai": bool(os.getenv("OPENAI_API_KEY")),
    }


if os.path.isfile("out/index.html"):
    site = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    site.state = app.state
    site.mount("/api", app)
    site.mount("/", StaticFiles(directory="out", html=True))
