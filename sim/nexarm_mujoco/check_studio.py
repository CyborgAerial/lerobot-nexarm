"""Integration checks: MUJOCO_GL=egl xvfb-run -a .venv/bin/python check_studio.py"""

import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image


class TestStudio(unittest.TestCase):
    def test_capture(self):
        from studio import Studio

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            app = Studio(root)
            self.addCleanup(app.close)
            app.update_idletasks()
            app.record.invoke()
            app.sliders[0].set(2300)
            for _ in range(18):
                app.tick()
            app.pause.invoke()
            app.tick()
            app.save.invoke()
            (ep,) = root.glob("episode-*")
            frames = [json.loads(line) for line in (ep / "frames.jsonl").read_text().splitlines()]
            self.assertEqual(len(frames), 18)
            self.assertEqual(frames[0]["action"][0], 2300)
            self.assertEqual(frames[0]["state"][0], 2048)
            self.assertGreater(frames[-1]["state"][0], 2200)
            for cam in ("front", "wrist"):
                self.assertEqual(len(list((ep / cam).glob("*.jpg"))), 18)
                with Image.open(ep / cam / "000017.jpg") as img:
                    self.assertEqual(img.size, (640, 480))
                    self.assertGreater(img.getextrema()[0][1], 100)
            app.reset.invoke()
            self.assertEqual(app.sliders[0].get(), 2048)
            app.record.invoke()
            app.tick()
            app.discard()
            self.assertEqual(list(root.iterdir()), [ep])


if __name__ == "__main__":
    unittest.main()
