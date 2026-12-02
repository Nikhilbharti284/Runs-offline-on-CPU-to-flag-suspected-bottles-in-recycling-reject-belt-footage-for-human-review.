import csv
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import audit
from tools.evaluate import evaluate


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.video = self.root / "test.mp4"
        self.run = self.root / "result"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=320x180:r=8",
                        "-t", "5", "-threads", "1", "-pix_fmt", "yuv420p", str(self.video)], check=True)

    def test_real_detector_negative(self):
        audit.scan(self.video, self.run, .45)
        self.assertEqual(json.loads((self.run / "run.json").read_text())["sampled_seconds"], 5)
        self.assertEqual(list(self.run.glob("*.mp4")), [])
        with self.assertRaises(ValueError):
            audit.scan(self.video, self.run, .45)

    def test_positive_partial_window_and_metrics(self):
        with patch.object(audit.BottleDetector, "annotate", side_effect=[0.] * 16 + [.9] * 4):
            audit.scan(self.video, self.run, .45)
        clip, = self.run.glob("*.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(clip), "-f", "null", "-"], check=True)
        with patch("sys.stdout", new_callable=io.StringIO) as stream:
            audit.export(self.run)
            row, = csv.DictReader(io.StringIO(stream.getvalue()))
        self.assertEqual((row["start"], row["end"], row["decision"]), ("4.0", "5.0", "pending"))
        truth = self.root / "truth.csv"
        truth.write_text("seconds\n1\n4\n4.5\n")
        report = evaluate(self.run, truth)
        self.assertEqual(report["window_coverage"], 2/3)
        self.assertEqual(report["false_windows_per_hour"], 0)
        self.assertEqual(report["review_fraction"], .2)
        truth.write_text("seconds\n")
        self.assertEqual(evaluate(self.run, truth)["false_windows_per_hour"], 720)
        truth.write_text("seconds\n5\n")
        with self.assertRaises(ValueError):
            evaluate(self.run, truth)

    def test_bad_input_does_not_publish(self):
        self.video.write_bytes(b"invalid")
        with self.assertRaises(ValueError):
            audit.scan(self.video, self.run, .45)
        self.assertFalse(self.run.exists())
