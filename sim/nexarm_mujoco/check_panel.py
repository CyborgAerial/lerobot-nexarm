"""xvfb-run -a .venv/bin/python check_panel.py"""

import tempfile
import time
import unittest
from pathlib import Path

from studio import HERE, Studio


class TestPanel(unittest.TestCase):
    def test_panel(self):
        with tempfile.TemporaryDirectory() as temp:
            app = Studio(Path(temp))
            self.addCleanup(app.close)
            app.act_btn.invoke()
            app.update()
            panel = app.lab
            panel.dataset.set(str(next(HERE.glob("recordings/batch-*/lerobot-*"))))
            panel.steps.set("2")
            panel.trials.set("1")
            panel.train.invoke()

            def wait():
                deadline = time.monotonic() + 100
                while panel.proc and time.monotonic() < deadline:
                    app.update()
                    time.sleep(0.04)
                self.assertIsNone(panel.proc)
                print(panel.message.get())

            wait()
            self.assertTrue((Path(panel.policy.get()) / "model.safetensors").exists())
            panel.watch.invoke()
            wait()
            self.assertTrue((panel.dest / "scores.jsonl").exists())
            self.assertIsNotNone(panel.photo)
            panel.watch.invoke()
            panel.stop.invoke()
            wait()
            self.assertTrue((panel.dest / "STOP").exists())


if __name__ == "__main__":
    unittest.main()
