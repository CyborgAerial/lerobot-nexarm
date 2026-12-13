"""Integration test for randomized simulation capture."""

import json
import tempfile
import unittest
from pathlib import Path


class BatchTest(unittest.TestCase):
    def test_randomized(self):
        from generate import generate

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            generate(root, 2, 42)
            paths = sorted(root.glob("episode-*"))
            self.assertEqual(len(paths), 2)
            params = []
            for p in paths:
                data = json.loads((p / "domain.json").read_text())
                self.assertGreaterEqual(data["min_lift_m"], 0.05)
                params.append(data["cube_xyz"])
                rows = [json.loads(r) for r in (p / "frames.jsonl").read_text().splitlines()]
                for cam in ("front", "wrist"):
                    self.assertEqual(len(list((p / cam).glob("*.jpg"))), len(rows))
                self.assertGreater(len({tuple(r["action"]) for r in rows}), 50)
                for row in rows:
                    self.assertLess(abs(row["timestamp"] - row["sim_time"]), 0.0011)
            self.assertNotEqual(*params)
            (root / "STOP").touch()
            generate(root, 3, 42)
            self.assertEqual(len(list(root.glob("episode-*"))), 2)


if __name__ == "__main__":
    unittest.main()
