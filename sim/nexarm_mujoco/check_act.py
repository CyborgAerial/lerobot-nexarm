"""Run with .venv-export/bin/python check_act.py against a generated batch."""

import json
import tempfile
import unittest
from pathlib import Path


class TestPolicy(unittest.TestCase):
    def test_roundtrip(self):
        import act_worker as act

        root = next(p for p in act.HERE.glob("recordings/batch-*") if any(p.glob("episode-*")))
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            act.train(root, dest, 2, 2, 11)
            self.assertTrue((dest / "policy/model.safetensors").is_file())
            act.evaluate(dest / "policy", dest, 1, 700)
            result = json.loads((dest / "scores.jsonl").read_text())
            self.assertEqual(result["seed"], 700)
            self.assertEqual(len(result["commands"]), 180)
            self.assertTrue((dest / "view.jpg").is_file())


if __name__ == "__main__":
    unittest.main()
