"""Usage: python acceptance.py [https://.../api]. Without URL, verify database rows too."""

import os, sys, time, hashlib, json, statistics
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import httpx
from websockets.sync.client import connect

url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
client = httpx.Client(base_url=url + "/", timeout=15)


def get(path):
    return client.get(path).raise_for_status().json()


def post(path, **kw):
    return client.post(path, json=kw).raise_for_status().json()


assert get("health")["vehicles"] == 1000
assert (
    client.post("operations", json={"action": "deploy", "confirm": True}).status_code
    == 401
)
token = post("session")["token"]
client.headers["X-Session"] = token
assert (
    client.post("operations", json={"action": "erase", "confirm": True}).status_code
    == 422
)
assert (
    client.post("operations", json={"action": "deploy", "confirm": False}).status_code
    == 409
)
assert client.post("ask", json={"text": "delete all records"}).status_code == 422
assert (
    client.post(
        "ask", json={"text": "101 vehicles above 60 mph with AC on"}
    ).status_code
    == 422
)
result = post("ask", text="Up to 100 vehicles above 60 mph with AC on")
assert 0 < len(result["rows"]) <= 100 and all(
    v["speed"] > 60 and v["ac"] for v in result["rows"]
)
print("query", result["summary"])
e = get("alerts")[0]
assert e["evidence"]["label"] == e["kind"]
explanation = post("ask", text="Explain " + e["vehicle"])
assert explanation["rows"] and e["kind"] in explanation["summary"]
print(explanation["summary"])
initial = get("operations")["inventory"]
assert (
    post("operations", action="deploy", count=100, confirm=True)["job"]["phase"]
    == "queued"
)


def check_db(job):
    if len(sys.argv) > 1:
        return
    import psycopg2

    with closing(psycopg2.connect(os.environ["DATABASE_URL"])) as db, db.cursor() as c:
        c.execute(
            "SELECT state FROM operations WHERE scope=%s",
            (hashlib.sha256(token.encode()).hexdigest(),),
        )
        assert job == c.fetchone()[0]["jobs"][0]
        print("SQL job matches API")


def read(_):
    t = time.perf_counter()
    assert len(get("vehicles")) == 1000
    return 1000 * (time.perf_counter() - t)


start = time.perf_counter()
with ThreadPoolExecutor(4) as pool:
    lat = sorted(pool.map(read, range(20)))
print(
    "20 reads, concurrency 4: median ms %.1f, p95 %.1f, requests/s %.2f"
    % (statistics.median(lat), lat[18], 20 / (time.perf_counter() - start))
)
ws = (
    url.replace("https:", "wss:").replace("http:", "ws:") + "/stream?vehicle_id=EV-0004"
)
for _ in range(2):
    with connect(ws, open_timeout=12) as sock:
        a = json.loads(sock.recv(timeout=12))
        b = json.loads(sock.recv(timeout=12))
        assert a["timestamp"] != b["timestamp"] and b["vehicles"][0]["id"] == "EV-0004"
print("WebSocket connected, updated, reconnected")
for _ in range(18):
    job = get("operations")["job"]
    if job["phase"] == "complete":
        break
    time.sleep(2)
assert (
    len(job["items"]) == 100
    and sum(v["state"] == "succeeded" for v in job["items"]) == 95
    and sum(v["state"] == "failed" for v in job["items"]) == 5
)
check_db(job)
print("95 succeeded, 5 failed")
s = post("operations", action="rollback", confirm=True)
check_db(s["job"])
assert s["inventory"] == initial and all(
    s["versions"].get(v["id"], v["previous"]) == v["previous"] for v in job["items"]
)
s = post("operations", action="flash", confirm=True, vehicle="EV-0001")
assert len(s["audit"]) == 4 and s["commands"]["EV-0001"] == "Lights flashed"
assert client.get("operations", headers={"X-Session": "z" * 43}).status_code == 401
assert not client.get(
    "operations", headers={"X-Session": post("session")["token"]}
).json()["audit"]
print("Rollback, audit, commands, isolation verified")
