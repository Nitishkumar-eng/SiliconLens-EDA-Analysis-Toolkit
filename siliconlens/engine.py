"""Immutable run records, compatible comparisons and constrained frontiers."""

import csv
import hashlib
import json
import math
import re
import sqlite3
from pathlib import Path

from .parse import parse

CONTEXT = (
    "design",
    "technology",
    "corner",
    "stage",
    "constraints",
    "workload",
    "tools",
)
MAXIMIZE = {"setup_ns", "hold_ns", "coverage_pct", "throughput"}
DEFAULT = {
    "area_um2": 2,
    "power_mw": 2,
    "setup_ns": 0.05,
    "hold_ns": 0.005,
    "cycles": 2,
    "cells": 2,
    "logic_cells": 2,
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(data):
    return json.dumps(data, sort_keys=True, allow_nan=False)


def issues(run):
    m = run["metrics"]
    failures = [k for k in ("setup_ns", "hold_ns") if m.get(k, 0) < 0]
    failures.extend(
        k for k in ("errors", "fatals", "sim_errors", "drc") if m.get(k, 0) > 0
    )
    if any(p["violated"] for p in run.get("paths", [])):
        failures.append("path violation")
    return failures


def compatible(a, b, keys):
    fields = list(CONTEXT)
    if not all(isinstance(r.get("tools"), dict) and r["tools"] for r in (a, b)):
        raise ValueError("Missing tool versions")
    if "power_mw" in keys:
        fields.append("activity")

    def known(v):
        if isinstance(v, dict):
            return bool(v) and all(known(x) for x in v.values())
        return isinstance(v, str) and v.strip().lower() not in (
            "",
            "unknown",
            "n/a",
            "none",
            "unspecified",
            "?",
        )

    bad = [k for k in fields if not known(a.get(k)) or a.get(k) != b.get(k)]
    if not a.get("repo") or a.get("repo") != b.get("repo"):
        bad.append("repo")
    for k in keys:
        if any(
            k not in r["metrics"] or not math.isfinite(r["metrics"][k]) for r in (a, b)
        ):
            bad.append(k)
    if bad or not keys:
        raise ValueError("Incompatible or missing " + ", ".join(bad or ["objectives"]))


def compare(a, b, limits):
    compatible(a, b, limits)
    rows = []
    for key, limit in limits.items():
        if not math.isfinite(limit) or limit < 0:
            raise ValueError("Expected finite nonnegative threshold")
        x, y = a["metrics"][key], b["metrics"][key]
        absolute = key.endswith("_ns")
        delta = y - x
        if not absolute and x:
            delta = 100 * delta / abs(x)
        loss = -delta if key in MAXIMIZE else delta
        threshold = limit if absolute or x else 0
        rows.append(
            dict(
                metric=key,
                before=x,
                after=y,
                delta=round(delta, 8),
                unit="ns" if absolute else "%" if x else "raw",
                regression=loss > threshold + 1e-12
                or (key in ("setup_ns", "hold_ns") and y < 0),
            )
        )
    return rows


def frontier(runs, keys):
    if not runs:
        raise ValueError("Empty frontier")
    if len(set(keys)) < 2:
        raise ValueError("At least two distinct objectives required")
    for r in runs:
        compatible(runs[0], r, keys)

    def scores(r):
        return [r["metrics"][k] * (-1 if k in MAXIMIZE else 1) for k in keys]

    valid = [r for r in runs if not issues(r)]

    def dominates(x, y):
        pairs = list(zip(scores(x), scores(y)))
        return all(i <= j for i, j in pairs) and any(i < j for i, j in pairs)

    return [r["id"] for r in valid if not any(dominates(other, r) for other in valid)]


def read_manifest(filename):
    path = Path(filename)
    spec = json.loads(path.read_text())
    records = []
    for item in spec["runs"]:
        entry = {**spec.get("contexts", {}).get(item.get("context"), {}), **item}
        if not re.fullmatch("[a-f0-9]{40}", entry["commit"]):
            raise ValueError("Full commit SHA required")
        data = (path.parent / entry["file"]).read_bytes()
        sha = digest(data)
        if entry.get("sha256", sha) != sha:
            raise ValueError("Report digest mismatch " + entry["file"])
        entry.update(sha256=sha)
        if not re.fullmatch(r"[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+", entry["repo"]):
            raise ValueError("Expected owner/repository")
        if not entry.get("path") or not entry.get("design"):
            raise ValueError("Source and design are required")
        text = data.decode()
        fmt = entry.get("format", "eda")
        if fmt == "table":
            rows = list(csv.DictReader(text.splitlines()))
            if not rows:
                raise ValueError("Empty table")
            for row in rows:
                params = {k: row[k] for k in entry["parameters"]}
                metrics = {k: float(row[col]) for k, col in entry["columns"].items()}
                if not metrics or not all(math.isfinite(v) for v in metrics.values()):
                    raise ValueError("Invalid table metrics")
                records.append(
                    dict(
                        entry,
                        id=entry["id"]
                        + " "
                        + " ".join(f"{k}={v}" for k, v in params.items()),
                        parameters=params,
                        metrics=metrics,
                        paths=[],
                    )
                )
        else:
            m, paths, versions = parse(text, fmt, entry.get("time_unit", "ns"))
            tools = dict(entry.get("tools", {}))
            for tool, version in versions.items():
                if tool in tools and tools[tool] != version:
                    raise ValueError("Tool version conflicts with banner")
                tools[tool] = version
            if fmt == "exchange":
                rows = [
                    r
                    for r in csv.DictReader(text.splitlines())
                    if r["workload"] == "exchange"
                ]
                signature = sorted(
                    tuple(
                        r[k]
                        for k in (
                            "routing",
                            "workers",
                            "seed",
                            "packets",
                            "core0",
                            "core1",
                            "core2",
                            "core3",
                        )
                    )
                    for r in rows
                )
                entry["workload"] += " / " + digest(canonical(signature).encode())
            records.append(dict(entry, metrics=m, paths=paths, tools=tools))
    if not records or len({r["id"] for r in records}) != len(records):
        raise ValueError("Empty or duplicate run IDs")
    return spec, records


def analyze(spec, records):
    by_id = {r["id"]: r for r in records}
    comparisons = []
    for cfg in spec.get("compare", []):
        a, b = by_id[cfg["before"]], by_id[cfg["after"]]
        limits = cfg.get("limits", DEFAULT)
        try:
            changes = compare(a, b, limits)
            comparisons.append({**cfg, "limits": limits, "changes": changes})
        except ValueError as e:
            comparisons.append(dict(cfg, blocked=str(e)))
    fronts = []
    for cfg in spec.get("pareto", []):
        group = [r for r in records if r.get("context") == cfg["context"]]
        fronts.append(dict(cfg, optimal=frontier(group, cfg["keys"])))
    return dict(runs=records, comparisons=comparisons, fronts=fronts)


def archive(db, results):
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS runs(hash TEXT PRIMARY KEY, repo TEXT, revision TEXT, name TEXT, data TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS analyses(hash TEXT PRIMARY KEY, data TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP)"
        )
        for r in results["runs"]:
            s = canonical(r)
            conn.execute(
                "INSERT OR IGNORE INTO runs(hash,repo,revision,name,data) VALUES(?,?,?,?,?)",
                (digest(s.encode()), r["repo"], r["commit"], r["id"], s),
            )
        s = canonical(results)
        conn.execute(
            "INSERT OR IGNORE INTO analyses(hash,data) VALUES(?,?)",
            (digest(s.encode()), s),
        )
