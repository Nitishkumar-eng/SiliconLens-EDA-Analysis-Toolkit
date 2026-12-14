import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from siliconlens.engine import (
    analyze,
    archive,
    compare,
    frontier,
    issues,
    read_manifest,
)
from siliconlens.parse import parse
from siliconlens.report import alerts, render

SAMPLE = Path("examples/portfolio.json")


class Portfolio(unittest.TestCase):
    def setUp(self):
        self.spec, self.rows = read_manifest(SAMPLE)
        self.by = {r["id"]: r for r in self.rows}
        self.a, self.b = self.by["Baseline"], self.by["Operand isolation"]
        self.report = analyze(self.spec, self.rows)

    def test_real_projects(self):
        self.assertEqual(len(set(r["repo"] for r in self.rows)), 11)
        self.assertEqual(len(self.rows), 26)
        self.assertEqual(sum(len(r["paths"]) for r in self.rows), 6)
        for name, key, value in [
            ("Tournament", "logic_cells", 3280),
            ("Bridge and peripherals", "logic_cells", 344),
            ("Clean test", "requests", 1335),
            ("Seed 17 trace", "samples", 51),
            ("Ping-pong DMA", "cycles", 839),
            ("PDR proofs", "proofs", 2),
            ("Stuck-at coverage", "detected", 245),
            ("sync_fifo 8 × 4", "cells", 115),
            ("Verilator log extract", "finishes", 2),
            ("2 VC × 4 slots", "setup_ns", 6.82121),
            ("Compact packets", "cycles", 35295),
            ("Cache placement", "setup_ns", 7.20036),
        ]:
            self.assertEqual(self.by[name]["metrics"][key], value)

    def test_real_alert(self):
        self.assertEqual(
            list(alerts(self.report)), ["Operand isolation · power_mw +3.513%"]
        )
        self.assertAlmostEqual(self.a["metrics"]["power_mw"], 0.8029834)
        self.assertEqual(self.a["metrics"]["hold_ns"], 0.0093)
        self.assertTrue(self.a["paths"][0]["largest_step"])

    def test_incompatible(self):
        for key in (
            "constraints",
            "technology",
            "corner",
            "stage",
            "design",
            "tools",
            "workload",
            "activity",
            "repo",
        ):
            for value in (None, "changed"):
                b = dict(self.b, **{key: value})
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    compare(self.a, b, {"power_mw": 2})

    def test_unknown(self):
        a = dict(self.a, tools={"sta": "unknown"})
        with self.assertRaises(ValueError):
            compare(a, a, {"area_um2": 2})

    def test_gate_rejects_bad_pair(self):
        self.b["technology"] = "Other"
        report = analyze(dict(compare=self.spec["compare"]), self.rows)
        self.assertIn("technology", next(alerts(report)))

    def test_area_and_timing(self):
        self.b["metrics"].update(area_um2=15000, setup_ns=-0.001, hold_ns=-0.002)
        deltas = compare(self.a, self.b, dict(area_um2=2, setup_ns=50, hold_ns=1))
        self.assertTrue(all(r["regression"] for r in deltas))
        self.assertEqual(
            frontier([self.a, self.b], ["power_mw", "area_um2"]), ["Baseline"]
        )

    def test_frontier(self):
        self.assertEqual(
            self.report["fronts"][0]["optimal"], ["Router virtual_channels=1 depth=2"]
        )
        self.assertEqual(len(self.report["fronts"][1]["optimal"]), 2)
        with self.assertRaises(ValueError):
            frontier([self.a, self.by["Cache placement"]], ["area_um2"])

    def test_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "history.sqlite"
            for _ in range(2):
                archive(db, self.report)
            with sqlite3.connect(db) as con:
                self.assertEqual(
                    con.execute("SELECT count(*) FROM runs").fetchone()[0], 26
                )
                self.assertEqual(
                    con.execute(
                        "SELECT count(distinct revision) FROM runs WHERE repo=?",
                        (self.by["Compact packets"]["repo"],),
                    ).fetchone()[0],
                    3,
                )

    def test_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "input.json"
            f.write_text(
                json.dumps(
                    {
                        "runs": [
                            dict(
                                self.a,
                                file=str(Path("examples/isolated.rpt").resolve()),
                            )
                        ]
                    }
                )
            )
            with self.assertRaisesRegex(ValueError, "digest"):
                read_manifest(f)

    def test_html_and_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            cmd = [
                sys.executable,
                "-m",
                "siliconlens",
                "report",
                str(SAMPLE),
                "--out",
                tmp,
            ]
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            result = subprocess.run(cmd + ["--gate"], capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn("power_mw", result.stdout)
            self.a["design"] = "<script>fake()</script>"
            render(self.report, tmp)
            html = (Path(tmp) / "index.html").read_text()
            self.assertIn("&lt;script&gt;fake()", html)
            self.assertNotIn("<script>fake()", html)

    def test_units(self):
        self.assertEqual(
            parse("worst slack min -5", time_unit="ps")[0]["hold_ns"], -0.005
        )
        self.assertEqual(parse("Power (uW)\nTotal 1 2 3 6")[0]["power_mw"], 0.006)
        with self.assertRaises(ValueError):
            parse("Total 1 2 3 6")

    def test_violation(self):
        text = (
            Path("examples/router.rpt")
            .read_text()
            .replace("6.82121   slack (MET)", "-0.003   slack (VIOLATED)")
        )
        m, paths, _ = parse(text)
        self.assertTrue(issues(dict(metrics=m, paths=paths)))
        self.assertEqual(m["setup_ns"], -0.003)
        with self.assertRaises(ValueError):
            parse("Startpoint: a\nEndpoint: b")

    def test_bad_logs(self):
        self.assertEqual(parse("%Error: bad")[0]["sim_errors"], 1)
        for data, fmt in [
            ("", "eda"),
            ("UVM_ERROR : 1", "eda"),
            ("PAIR 1\nPAIR 3", "trace"),
            ("Number of cells: x", "eda"),
        ]:
            with self.assertRaises(ValueError):
                parse(data, fmt)
