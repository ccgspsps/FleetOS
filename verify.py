"""Run against the local simulator and its database."""

import json
import time
from datetime import datetime
from contextlib import closing
from statistics import median
from urllib.request import urlopen
from websockets.sync.client import connect
from main import connect as database


def api(path):
    with urlopen("http://127.0.0.1:8000/vehicles" + path, timeout=5) as r:
        return json.load(r)


fleet = api("")
assert len({v["id"] for v in fleet}) == len(fleet) == 1000
assert all(0 <= v["battery"] <= 100 for v in fleet)
test = "EV-1000"
url = "ws://127.0.0.1:8000/stream"


def receive(ws):
    return json.loads(ws.recv(timeout=10))["vehicles"]


with closing(database()) as db, db.cursor() as c:
    db.autocommit = True
    with connect(url) as ws:
        receive(ws)
        times = []
        delays = []
        for i in range(5):
            rows = receive(ws)
            received = time.time()
            assert len(rows) == 1000
            sample = rows[0]
            times.append(datetime.fromisoformat(sample["timestamp"]).timestamp())
            delays.append(round(1000 * (received - times[-1])))
            assert sample == api("/EV-0001/history?limit=1")[0]
            c.execute(
                "SELECT data FROM telemetry WHERE vehicle_id=%s AND sampled_at=%s",
                ("EV-0001", sample["timestamp"]),
            )
            assert sample == c.fetchone()["data"]
        print(
            "Full fleet receive latency ms",
            delays,
            "median",
            median(delays),
            "cadence seconds",
            round((times[-1] - times[0]) / 4, 3),
            flush=True,
        )
        c.execute(
            "INSERT INTO paused VALUES (%s,now()+interval '35 seconds') ON CONFLICT(vehicle_id) DO UPDATE SET until_time=excluded.until_time",
            (test,),
        )
        try:
            last = api("/" + test)["timestamp"]
            for i in range(3):
                row = receive(ws)[-1]
                assert row["timestamp"] == last
            assert row["status"] == "Offline" and row["connectivity"] == "Offline"
            print("Offline after 3 missed samples", flush=True)
        finally:
            c.execute("DELETE FROM paused WHERE vehicle_id=%s", (test,))
    with connect(url + "?vehicle_id=" + test) as ws:
        receive(ws)
        recovered = receive(ws)[0]
        assert recovered["connectivity"] == "Online" and recovered["timestamp"] != last
        print("Reconnected and recovered", recovered["id"])
