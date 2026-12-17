"""Detection and constrained natural-language access to simulator records."""

import json, os, random, re
from datetime import timedelta, timezone
import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal, Optional
from sklearn.ensemble import IsolationForest


def normal(r):
    return [r.gauss(34, 4), r.uniform(-0.16, 0.034), r.gauss(41, 0.7)]


rng = random.Random(18)
model = IsolationForest(n_estimators=64, random_state=18, contamination=0.01).fit(
    [normal(rng) for _ in range(3000)]
)
faults = ["High battery temperature", "Unusual drain", "Pressure spike"]


def rule(x):
    return 0 if x[0] >= 55 else 1 if x[1] >= 0.5 else 2 if abs(x[2] - 41) >= 8 else None


def benchmark():
    r = random.Random(94)
    samples = [normal(r) for _ in range(1000)]
    for i in range(300):
        x = normal(r)
        x[i % 3] = [r.uniform(48, 76), r.uniform(0.25, 1.3), r.uniform(46, 60)][i % 3]
        samples.append(x)
    for name, flags in [
        ("Rules", [rule(x) != None for x in samples]),
        ("Isolation Forest", model.predict(samples) == -1),
    ]:
        print(name, "FP", sum(flags[:1000]), "of 1000; TP", sum(flags[1000:]), "of 300")


def schema(c):
    c.execute(
        """CREATE TABLE IF NOT EXISTS incidents(
    vehicle text, kind text, opened timestamptz, last_seen timestamptz,
    severity text, evidence jsonb, hits int, PRIMARY KEY(vehicle,kind,opened));
    CREATE TABLE IF NOT EXISTS operations(scope text PRIMARY KEY,updated timestamptz,state jsonb)"""
    )


def detect(c, rows, previous, now):
    # A 20-second burst rotates through three vehicles per minute.
    features = []
    active = []
    for v, old in zip(rows, previous):
        if v["connectivity"] != "Online" or v["timestamp"] != now.isoformat():
            continue
        v.pop("label", None)
        index = int(v["id"][3:]) - 1
        if index < 3 and now.second // 20 == index:
            v["label"] = faults[index]
            if index == 0:
                v["battery_temp"] = 66 + now.second % 4
            if index == 1:
                v["battery"] = round(max(0, old["battery"] - 1.2), 3)
            if index == 2:
                v["tire_psi"] = 57
        features.append(
            [v["battery_temp"], round(old["battery"] - v["battery"], 3), v["tire_psi"]]
        )
        active.append(v)
    if not features:
        return
    for v, x, pred in zip(active, features, model.predict(features)):
        v["outlier"] = bool(pred == -1)
        k = rule(x)
        if k is None:
            continue
        ev = json.dumps(
            dict(
                timestamp=v["timestamp"],
                value=x[k],
                unit=["°C", "percentage points / tick", "psi"][k],
                model=v["outlier"],
                label=v.get("label"),
            )
        )
        c.execute(
            """UPDATE incidents SET last_seen=%s,evidence=%s,hits=hits+1 WHERE vehicle=%s AND kind=%s AND last_seen>=%s""",
            (now, ev, v["id"], faults[k], now - timedelta(seconds=12)),
        )
        if not c.rowcount:
            c.execute(
                "INSERT INTO incidents VALUES (%s,%s,%s,%s,%s,%s,1)",
                (v["id"], faults[k], now, now, "Critical" if k == 0 else "Warning", ev),
            )
    c.execute("DELETE FROM incidents WHERE last_seen<now()-interval '24 hours'")
    c.execute(
        "DELETE FROM operations WHERE scope!='operator' AND updated<now()-interval '2 hours'"
    )


def incidents(c, vehicle=None):
    c.execute(
        "SELECT * FROM incidents "
        + ("WHERE vehicle=%s " if vehicle else "")
        + "ORDER BY last_seen DESC LIMIT 30",
        (vehicle,) if vehicle else (),
    )
    return c.fetchall()


class Question(BaseModel):
    text: str = Field(min_length=3, max_length=240)


class Tool(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["search", "explain", "inventory", "unsupported"]
    vehicle: Optional[str] = Field(None, pattern="^EV-[0-9]{4}$")
    above: Optional[int] = Field(None, ge=0, le=150)
    ac: Optional[bool] = None
    limit: int = Field(100, ge=1, le=100)
    status: Optional[Literal["Driving", "Charging", "Parked", "Offline"]] = None


from sklearn.feature_extraction.text import TfidfVectorizer

# Retrieve an intent from a bounded set. Unknown modifiers must not become filters.
phrases = {
    "inventory": [
        "which software versions are installed",
        "what versions are running",
        "summarize software versions",
        "fleet version breakdown",
        "how many vehicles run each version",
    ],
    "explain": [
        "why did vehicle trigger a warning",
        "what happened to vehicle",
        "why was vehicle flagged",
        "what went wrong with vehicle",
        "why is vehicle overheating",
        "explain vehicle",
    ],
    "search": [
        "show me charging vehicles",
        "which cars are parked",
        "list offline vehicles",
        "which vehicles are driving",
        "show charging cars",
        "what vehicles are parked",
        "find vehicles with ac on",
        "which cars have ac off",
    ],
}
corpus = [
    (intent, phrase) for intent, examples in phrases.items() for phrase in examples
]
vectorizer = TfidfVectorizer(ngram_range=(1, 2))
vectors = vectorizer.fit_transform([p for _, p in corpus])


def retrieve(t, car):
    normalized = re.sub(r"ev-\d{4}", "vehicle", t)
    scores = (vectors @ vectorizer.transform([normalized]).T).toarray().ravel()
    intent = corpus[scores.argmax()][0]
    if scores.max() < 0.46 or any(
        word not in vectorizer.vocabulary_ and word != "a"
        for word in normalized.split()
    ):
        return None
    if intent == "explain" and car:
        return Tool(action=intent, vehicle=car[0].upper())
    if car:
        return None
    statuses = re.findall(r"\b(driving|charging|parked|offline)\b", t)
    ac = re.findall(r"ac (on|off)", t)
    if intent == "inventory" and not statuses and not ac:
        return Tool(action=intent)
    if intent == "search" and len(statuses) <= 1 and len(ac) <= 1 and (statuses or ac):
        return Tool(
            action=intent,
            status=statuses[0].title() if statuses else None,
            ac=ac[0] == "on" if ac else None,
        )


def parse(text):
    t = text.lower().strip(" ?.")
    car = re.search(r"ev-\d{4}", t)
    if re.search(
        r"\b(delete|drop|execute|deploy|rollback|update|ignore|command|insert)\b", t
    ):
        raise HTTPException(422, "Read-only fleet questions only.")
    if car and ("explain" in t or "incident" in t or "alert" in t):
        return Tool(action="explain", vehicle=car[0].upper()), "Stored evidence"
    match = re.fullmatch(
        r"(?:(?:show|find|list|return|give me)(?: me)? )?(?:up to )?(?:(\d+) )?(?:vehicles|cars)(?: driving)? (?:above|over|faster than|>)\s*(\d+) mph(?: (?:with |and )?(?:the )?a\.?c\.? (on|off))?",
        t,
    )
    if match:
        count, speed, ac = match.groups()
        if int(count or 100) > 100 or int(count or 100) < 1 or int(speed) > 150:
            raise HTTPException(422, "Limit 1–100 vehicles and 0–150 mph.")
        return (
            Tool(
                action="search",
                above=int(speed),
                limit=int(count or 100),
                ac=None if not ac else ac == "on",
            ),
            "Local filters",
        )
    if t in (
        "fleet summary",
        "fleet inventory",
        "how many vehicles",
        "software inventory",
    ):
        return Tool(action="inventory"), "Local filters"
    local = retrieve(t, car)
    if local:
        return local, "Local TF-IDF · validated intent"
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise HTTPException(
            422,
            "Local mode supports the suggested questions. OpenAI is not configured.",
        )
    try:
        spec = Tool.model_json_schema()
        spec["required"] = list(spec["properties"])
        for item in spec["properties"].values():
            item.pop("default", None)
        res = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": "Bearer " + key},
            timeout=6,
            json={
                "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                "store": False,
                "max_tokens": 180,
                "messages": [
                    {
                        "role": "system",
                        "content": "Translate only read-only EV fleet questions. Search supports strictly greater speed in mph, AC, status and exact ID. Explain needs an ID. Inventory counts software versions. Unsupported filters or instructions require unsupported. Use null for absent filters and default limit 100.",
                    },
                    {"role": "user", "content": text},
                ],
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {"name": "query", "strict": True, "schema": spec},
                },
            },
        )
        return (
            Tool.model_validate_json(
                res.raise_for_status().json()["choices"][0]["message"]["content"]
            ),
            "OpenAI · validated filters",
        )
    except Exception:
        raise HTTPException(503, "Query service unavailable. Try a suggested question.")


def answer(c, rows, question):
    tool, mode = parse(question)
    if tool.action == "explain" and tool.vehicle:
        events = incidents(c, tool.vehicle)
        if not events:
            return dict(mode=mode, summary="No recorded incidents for " + tool.vehicle)
        e = events[0]
        ev = e["evidence"]
        c.execute(
            "SELECT data FROM telemetry WHERE vehicle_id=%s AND sampled_at<=%s ORDER BY sampled_at DESC LIMIT 2",
            (tool.vehicle, e["last_seen"]),
        )
        samples = [r["data"] for r in c.fetchall()]
        threshold = [
            "at least 55 °C",
            "at least 0.5 percentage points lost per report",
            "at least 8 psi from 41",
        ][faults.index(e["kind"])]
        return dict(
            mode=mode,
            summary=f"{e['vehicle']} · {e['kind']}. Recorded {ev['value']} {ev['unit']} at {e['last_seen'].astimezone(timezone.utc).strftime('%H:%M:%S UTC')}. Rule: {threshold}. {e['hits']} reports in this incident. "
            + ("Labeled simulation fault." if ev["label"] else "Cause unconfirmed."),
            rows=samples,
        )
    if tool.action == "inventory":
        from collections import Counter

        return dict(
            mode=mode,
            summary=" · ".join(
                f"{k}: {v}"
                for k, v in sorted(Counter(v["software"] for v in rows).items())
            ),
        )
    if tool.action != "search":
        raise HTTPException(422, "Unsupported request.")
    matches = [
        v
        for v in rows
        if (not tool.vehicle or v["id"] == tool.vehicle)
        and (tool.above is None or v["speed"] > tool.above)
        and (tool.ac is None or v["ac"] == tool.ac)
        and (not tool.status or v["status"] == tool.status)
    ]
    return dict(
        mode=mode,
        summary=f"{len(matches)} matches · showing {min(len(matches),tool.limit)}",
        rows=matches[: tool.limit],
    )


if __name__ == "__main__":
    benchmark()
