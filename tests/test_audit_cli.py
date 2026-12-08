from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class AuditCLI(unittest.TestCase):
    def test_real_file_round_trip_then_rejects_tamper_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = root / "payload.csv"
            p.write_bytes(b"original")
            def go(*args, expected=0):
                run = subprocess.run([sys.executable, "-m", "btcyro.audit", *map(str, args)],
                                     text=True, capture_output=True)
                self.assertEqual(run.returncode, expected, run.stdout + run.stderr)
                return run.stdout.strip()
            sk, pk, m1, m2, h1, h2 = [root / x for x in ("priv", "pub", "m1", "m2", "h1", "h2")]
            go("keygen", sk, pk)
            go("publish", p, sk, m1, h1, "--dataset", "rice")
            self.assertEqual(go("verify", p, pk, m1, "--dataset", "rice", "--trusted-checkpoint", h1), "accepted")
            p.write_bytes(b"modified")
            self.assertEqual(go("verify", p, pk, m1, "--dataset", "rice",
                                "--trusted-checkpoint", h1, expected=1), "payload_changed")
            go("publish", p, sk, m2, h2, "--dataset", "rice", "--previous-history", h1)
            self.assertEqual(go("verify", p, pk, m2, "--dataset", "rice", "--trusted-checkpoint", h2), "accepted")
            p.write_bytes(b"original")
            self.assertEqual(go("verify", p, pk, m1, "--dataset", "rice",
                                "--trusted-checkpoint", h2, expected=1), "not_latest_checkpoint")
