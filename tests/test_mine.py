import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "mine.py"


def row(minute, thread="hidden-thread", text="private phrase", **extra):
    return dict(at=f"2001-02-03T00:{minute:02d}:00Z", role="user", thread=thread, text=text) | extra


class MineTests(unittest.TestCase):
    def run_cli(self, rows, *options, error=False):
        with tempfile.NamedTemporaryFile(prefix="hidden-path-") as source:
            for item in rows:
                raw = item if isinstance(item, bytes) else json.dumps(item).encode()
                source.write(raw + b"\n")
            source.flush()
            run = subprocess.run([sys.executable, "-B", str(SCRIPT), source.name, *options],
                                 capture_output=True, text=True, timeout=10)
        self.assertEqual(run.stderr, "")
        self.assertEqual(run.returncode, 2 if error else 0)
        for marker in ("private", "hidden", "2001-02", source.name):
            self.assertNotIn(marker, run.stdout)
        return json.loads(run.stdout)

    def test_filter_dedup_and_order(self):
        out = self.run_cli([row(8, id="hidden-id"), b"", row(4, role="assistant"),
                            row(2, inherited=True), row(2, automated=True),
                            row(8, id="hidden-id"), row(1, "other", id="hidden-id"),
                            row(8), row(8)], "--tz", "UTC")
        self.assertEqual(out["counts"], dict(messages=4, threads=2, duplicates=1, skipped=3, tied_sends=2))
        self.assertEqual(out["busiest_threads"]["lines"], [7, 1])
        self.assertEqual(out["busiest_threads"]["span_seconds"], 420)
        self.assertIsNone(out["longest_hiatus"])

    def test_inclusive_window_runs_and_hub(self):
        result = self.run_cli([row(i, t) for i, t in zip([0, 20, 21, 22, 23, 24, 30], "xaabaca")])
        self.assertEqual(result["busiest_threads"]["count"], 3)
        self.assertEqual(result["most_switches"]["count"], 4)
        self.assertEqual(result["hub_returns"]["count"], 2)
        self.assertEqual(result["hub_returns"]["hub_lines"], [2, 5, 7])
        self.assertEqual(result["hub_returns"]["span_seconds"], 600)
        result = self.run_cli([row(1, "a"), row(2, "a"), row(3, "b"), row(4, "a")],
                              "--minutes", "2")
        self.assertEqual(result["hub_returns"]["hub_lines"], [2, 4])
        self.assertEqual(result["most_switches"]["count"], 2)

    def test_signoff_and_repeated_phrases(self):
        out = self.run_cli([row(0, "a", "GOOD   night"), row(1, "b", "good night"),
                            row(3, "a", "Private"), row(8, "b", " private "),
                            row(9, "b", "晚安")])
        self.assertEqual(out["signoff"], dict(total=2, censored=1, median_seconds=120,
                         fastest=dict(seconds=120, lines=[2, 3], same_thread=False),
                         baseline_count=3, baseline_median_seconds=60))
        self.assertEqual(out["repeated_short"][0], dict(threads=2, messages=2, lines=[1, 2]))
        self.assertEqual(len(out["repeated_short"]), 2)
        out = self.run_cli([row(1, text="private.+"), row(2, text="private!"),
                            row(5, text="晚安")], "--cue", "PRIVATE.+")
        self.assertEqual(out["signoff"]["total"], 1)
        self.assertTrue(out["signoff"]["fastest"]["same_thread"])

    def test_days_and_elapsed_use_offsets(self):
        out = self.run_cli([row(1), row(2, at="2001-02-03T00:59:00+01:00"), row(3)])
        self.assertEqual(out["multiday"], dict(threads=1, most_days=2, lines=[2, 1]))
        self.assertEqual(out["longest_hiatus"], dict(seconds=120, lines=[2, 1]))

    def test_waiting_counts_threads_not_messages(self):
        rows = [row(1, "a", end=row(3)["at"]), row(2, "a", end=row(5)["at"]),
                row(3, "b", end=row(4)["at"]), row(4, "c", end=row(6)["at"]),
                row(4, "d", end=row(4)["at"]), row(4, "e")]
        out = self.run_cli(rows)
        self.assertEqual(out["waiting"], dict(with_end=5, total=6, peak_threads=2, lines=[2, 3]))

    def test_empty_and_censored(self):
        out = self.run_cli([])
        self.assertIsNone(out["waiting"]["peak_threads"])
        self.assertIsNone(out["busiest_threads"])
        self.assertIsNone(out["signoff"]["median_seconds"])
        out = self.run_cli([row(1, text="去睡觉")])
        self.assertEqual(out["signoff"]["censored"], 1)
        self.assertIsNone(out["signoff"]["fastest"])
        self.assertIsNone(out["most_switches"])
        self.assertIsNone(out["hub_returns"])

    def test_no_private_error_details(self):
        for bad in (b'{"private":', b'private\xff', row(1, at="2001-02-03T00:01:00"),
                    row(2, end=row(1)["at"]), row(2, thread=""), row(2, text=42),
                    row(2, automated="false")):
            self.assertEqual(self.run_cli([row(0), bad], error=True), dict(error="invalid_row", line=2))
        for options in (["--tz", "hidden-zone"], ["--private-flag"], ["--minutes", "hidden"]):
            self.assertIn("error", self.run_cli([], *options, error=True))


if __name__ == "__main__":
    unittest.main()
