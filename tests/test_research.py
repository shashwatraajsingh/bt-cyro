from dataclasses import replace
from hashlib import sha256
from itertools import product
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest
import numpy as np
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from btcyro import benchmark as b
from btcyro.integrity import demo, sign, verify
from btcyro.irrigation import DEMO, Stage, optimize

DATA = Path("data/rice.csv")


class PanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.train, cls.val, cls.test = b.cut(b.load_panel(DATA))

    def test_frozen_input_and_partition(self):
        self.assertEqual(sha256(DATA.read_bytes()).hexdigest(),
                         "ef9119c1158127084a7c4a077a780219a6fbcaa0cc5d151ce3a53d71365319b9")
        self.assertEqual(tuple(map(len, (self.train, self.val, self.test))), (9396, 1024, 1524))
        self.assertLess(max(r.year for r in self.train), min(r.year for r in self.val))
        self.assertLess(max(r.year for r in self.val), min(r.year for r in self.test))

    def test_duplicate_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bad.csv"
            header, first = DATA.read_text().splitlines()[:2]
            p.write_text(f"{header}\n{first}\n{first}\n")
            with self.assertRaisesRegex(ValueError, "duplicate key"):
                b.load_panel(p)

    def test_features_do_not_use_yield(self):
        item = self.train[0]
        np.testing.assert_equal(b.design([item]), b.design([replace(item, yield_kg_ha=987654)]))

    def test_seed_clusters_and_control(self):
        clean = b.target(self.train)
        altered, touched, flags, _ = b.corrupt(self.train, .25, 31)
        for lhs, rhs in zip(b.corrupt(self.train, .25, 31)[:3], (altered, touched, flags)):
            np.testing.assert_array_equal(lhs, rhs)
        np.testing.assert_array_equal(altered[~touched], clean[~touched])
        np.testing.assert_array_equal(altered != clean, touched)
        self.assertGreaterEqual(touched.mean(), .25)
        groups = {}
        for r, value in zip(self.train, touched):
            groups.setdefault((r.state, r.year//2), set()).add(bool(value))
        self.assertTrue(all(len(v) == 1 for v in groups.values()))
        w = b.weights(self.train, flags, 31)
        np.testing.assert_array_equal(sorted(w["simulated_provenance"]), sorted(w["shuffled_provenance"]))
        self.assertFalse(np.array_equal(w["simulated_provenance"], w["shuffled_provenance"]))
        np.testing.assert_array_equal(b.corrupt(self.train, 0, 31)[0], clean)

    def test_all_arms_preserve_test_coverage(self):
        r = b.run(DATA, fractions=(0, .25), seeds=(31,))
        self.assertEqual(r["split"]["test"], 1524)
        for c in r["cases"]:
            for s in c["models"].values():
                self.assertEqual(s["test"]["n"], 1524)
                self.assertTrue(np.isfinite(s["test"]["mae_kg_ha"]))

    def test_persistence_has_fallback_for_unseen_locations(self):
        a, b_row = self.train[:2]
        unknown = replace(a, state="unseen", district="unseen", yield_kg_ha=8)
        r = b.persistence([a, b_row], [unknown], [2, 10])
        self.assertEqual(r["mae_kg_ha"], 2)
        self.assertEqual(r["district_history_n"], 0)


class IntegrityTests(unittest.TestCase):
    def test_four_cases_and_declared_fallback(self):
        r = demo()["results"]
        self.assertEqual([x["bad_cases_detected"] for x in r], [1, 2, 2])
        self.assertTrue(all(x["clean_false_rejections"] == 0 for x in r))
        self.assertEqual([c["verdict"] for c in r[2]["cases"]],
                         ["accepted", "payload_changed", "rollback", "accepted"])
        self.assertTrue(r[2]["cases"][1]["fallback_used"])
        self.assertEqual(r[2]["cases"][1]["downstream_mae_kg_ha"], 200)

    def test_valid_same_version_fork_requires_independent_head(self):
        key = Ed25519PrivateKey.generate()
        one = sign(b"one", key, "x", 1, 100)
        two = sign(b"two", key, "x", 2, 110, one.identifier())
        fork = sign(b"fork", key, "x", 2, 110, one.identifier())
        common = dict(dataset="x", now=120, max_age=50, minimum_version=2)
        self.assertEqual(verify(b"fork", fork, key.public_key(), **common), "accepted")
        self.assertEqual(verify(b"fork", fork, key.public_key(), independent_history=(one, two),
                                **common), "not_latest_checkpoint")
        self.assertEqual(verify(b"two", two, key.public_key(), independent_history=(two,),
                                **common), "invalid_history")

    def test_scope_freshness_and_bad_key(self):
        key = Ed25519PrivateKey.generate()
        signed = sign(b"x", key, "a", 1, 20)
        args = dict(dataset="a", now=100, max_age=79, minimum_version=1)
        self.assertEqual(verify(b"x", signed, key.public_key(), **args), "outside_freshness_window")
        self.assertEqual(verify(b"x", signed, key.public_key(), **{**args, "dataset":"b"}),
                         "wrong_scope_or_version")
        self.assertEqual(verify(b"x", signed, Ed25519PrivateKey.generate().public_key(), **args),
                         "invalid_signature")


class IrrigationTests(unittest.TestCase):
    def test_matches_brute_force(self):
        case = (Stage("A", 15, 0, 1, 10), Stage("B", 20, 5, 4, 15))
        for budget in (0, 7, 20, 60):
            out = optimize(case, budget)
            best = max(sum(s.value(a) for s, a in zip(case, alloc))
                       for alloc in product(range(0, 11, 5), range(0, 16, 5)) if sum(alloc) <= budget)
            self.assertAlmostEqual(out["score"], best)
            self.assertLessEqual(out["used_mm"], budget)

    def test_equal_and_optimized_use_same_demo_budget(self):
        out = optimize(DEMO, 95)
        self.assertEqual(sum(s["equal_mm"] for s in out["stages"]), out["used_mm"])
        self.assertGreaterEqual(out["score"], out["equal_allocation_score"])

    def test_validation(self):
        with self.assertRaises(ValueError):
            optimize(DEMO, -5)
        with self.assertRaises(ValueError):
            optimize((Stage("bad", 0, 0, 1, 10),), 5)


class CLITests(unittest.TestCase):
    def test_end_to_end_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([sys.executable, "-m", "btcyro", "all", "--out", tmp],
                           check=True, capture_output=True)
            out = Path(tmp)
            obj = json.loads((out / "bundle.json").read_text())
            self.assertEqual(len(obj["yield"]["cases"]), 20)
            page = (out / "index.html").read_text()
            for phrase in ("1,524", "not farm advice", "Synthetic payloads", "Simulated provenance"):
                self.assertIn(phrase.lower(), page.lower())
