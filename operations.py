"""Isolated, expiring simulator workspaces. No external vehicle integration."""

import json, secrets, hashlib
from collections import Counter
from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from fastapi import HTTPException


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["deploy", "rollback", "flash", "close_windows"]
    confirm: StrictBool
    vehicle: str = Field(default="EV-0001", pattern=r"^EV-[0-9]{4}$")
    count: Literal[10, 50, 100] = 100
    version: Literal["2027.1.0", "2027.1.1"] = "2027.1.0"


def key(token):
    if not token or len(token) != 43:
        raise HTTPException(401, "Session required")
    return hashlib.sha256(token.encode()).hexdigest()


def create(c):
    token = secrets.token_urlsafe(32)
    c.execute(
        "INSERT INTO operations VALUES (%s,now(),%s)",
        (key(token), json.dumps(dict(versions={}, audit=[], jobs=[], commands={}))),
    )
    return token


def audit(state, message):
    state["audit"].insert(
        0, dict(at=datetime.now(timezone.utc).isoformat(), message=message)
    )
    del state["audit"][100:]


def save(c, scope, s):
    c.execute(
        "UPDATE operations SET state=%s,updated=now() WHERE scope=%s",
        (json.dumps(s), scope),
    )


def progress(s):
    if not s["jobs"]:
        return False
    job = s["jobs"][0]
    if job["phase"] == "running":
        for n, item in enumerate(job["items"]):
            if item["state"] == "running":
                item["state"] = "failed" if (n + 1) % 20 == 0 else "succeeded"
                if item["state"] == "succeeded":
                    s["versions"][item["id"]] = job["version"]
    elif job["phase"] != "queued":
        return False
    pending = [e for e in job["items"] if e["state"] == "queued"]
    for item in pending[:25]:
        item["state"] = "running"
    job["phase"] = "running" if pending else "complete"
    if not pending:
        audit(
            s,
            "Deployment complete · "
            + str(dict(Counter(x["state"] for x in job["items"]))),
        )
    return True


def advance_jobs(c):
    c.execute(
        """SELECT scope,state FROM operations WHERE state->'jobs'->0->>'phase' IN ('queued','running') FOR UPDATE SKIP LOCKED"""
    )
    for row in c.fetchall():
        if progress(row["state"]):
            save(c, row["scope"], row["state"])


def state(c, token, rows, action=None):
    scope = key(token)
    c.execute("SELECT state FROM operations WHERE scope=%s FOR UPDATE", (scope,))
    row = c.fetchone()
    if not row:
        raise HTTPException(401, "Session expired")
    s = row["state"]
    fleet = {v["id"]: v for v in rows}

    def version(v):
        return s["versions"].get(v["id"], v["software"])

    job = s["jobs"][0] if s["jobs"] else None
    if action:
        if not action.confirm:
            raise HTTPException(409, "Confirm this simulation first.")
        if action.action == "deploy":
            if job and job["phase"] in ["queued", "running"]:
                raise HTTPException(409, "Deployment already in progress.")
            group = [
                dict(id=v["id"], previous=version(v), state="queued")
                for v in rows
                if v["connectivity"] == "Online" and version(v) != action.version
            ][: action.count]
            if len(group) != action.count:
                raise HTTPException(409, "Not enough eligible vehicles.")
            job = dict(phase="queued", version=action.version, items=group)
            s["jobs"].insert(0, job)
            del s["jobs"][8:]
            audit(s, f"Queued {len(group)} vehicles for {action.version}")
        elif action.action == "rollback":
            if not job or job["phase"] != "complete":
                raise HTTPException(409, "No completed rollout.")
            eligible = [
                e
                for e in job["items"]
                if e["state"] == "succeeded"
                and version(fleet[e["id"]]) == job["version"]
            ]
            if not eligible:
                raise HTTPException(409, "No eligible vehicles.")
            for e in eligible:
                s["versions"][e["id"]] = e["previous"]
                e["state"] = "restored"
            job["phase"] = "rolled back"
            audit(s, f"Restored {len(eligible)} previous versions")
        else:
            if (
                action.vehicle not in fleet
                or fleet[action.vehicle]["connectivity"] != "Online"
            ):
                raise HTTPException(422, "Select an online vehicle.")
            s["commands"][action.vehicle] = (
                "Lights flashed" if action.action == "flash" else "Windows closed"
            )
            audit(s, action.vehicle + " · " + s["commands"][action.vehicle])
        save(c, scope, s)
    return dict(
        job=job,
        audit=s["audit"],
        versions=s["versions"],
        commands=s["commands"],
        inventory=Counter(version(v) for v in rows),
    )
