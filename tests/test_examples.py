import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-B", str(ROOT / "scripts" / "mine.py")]


class ExampleTests(unittest.TestCase):
    def analyze(self, *args, error=False):
        ran = subprocess.run(CLI + list(args), text=True, capture_output=True, timeout=10)
        self.assertEqual(ran.stderr, "")
        self.assertEqual(ran.returncode, 2 if error else 0)
        self.assertNotIn("secret", ran.stdout)
        return json.loads(ran.stdout)

    def test_railway_story(self):
        out = self.analyze(ROOT / "examples" / "railway.jsonl", "--cue", "就用这版")
        self.assertEqual(out["growing_run"], dict(messages=4, lines=[2, 4, 6, 8], lengths=[3, 6, 12, 24]))
        self.assertIn([8, 10], [pair["lines"] for pair in out["echoes"]])
        self.assertEqual(out["hub_returns"]["count"], 3)
        self.assertEqual(out["opening_cue"], dict(starts=2, standalone=2, lines=[5, 9]))
        self.assertEqual(out["signoff"]["fastest"]["lines"], [5, 6])
        self.assertFalse(out["signoff"]["fastest"]["same_thread"])

    def test_branch_selection_and_no_invisible_messages(self):
        def node(parent, body, hidden=False):
            return dict(parent=parent, message=dict(author=dict(role="user"),
                        content=dict(parts=[body]), create_time=978307200,
                        metadata=dict(is_visually_hidden_from_conversation=hidden)))
        chat = dict(id="secret-id", current_node="good", mapping={
            "root": node(None, "secret setup", True),
            "good": node("root", "secret chosen"),
            "other": node("root", "secret alternative")})
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "secret.json"
            path.write_text(json.dumps([chat]))
            result = self.analyze(path, "--format", "chatgpt", "--year", "2001")
            self.assertEqual(result["counts"]["messages"], 1)
            self.assertEqual(self.analyze(path, "--format", "chatgpt", "--year", "2000")
                             ["counts"]["outside_year"], 1)
            chat["mapping"]["root"]["parent"] = "good"
            path.write_text(json.dumps([chat]))
            self.assertIn("error", self.analyze(path, "--format", "chatgpt", error=True))

    def test_rollouts_forks_and_mirrors(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = []
            for n in range(3):
                path = Path(folder) / f"secret-{n}.jsonl"
                paths.append(path)
                records = [
                    dict(type="session_meta", payload=dict(id=str(n), forked_from_id="x" if n == 2 else None)),
                    dict(type="event_msg", timestamp=f"2000-02-02T01:00:0{n}Z",
                         payload=dict(type="user_message", message="secret")),
                    dict(type="response_item", payload=dict(type="message", role="user", text="secret"))]
                path.write_text("\n".join(json.dumps(r) for r in records))
            result = self.analyze(*paths, "--format", "codex")
            self.assertEqual(result["counts"]["messages"], 2)
            self.assertEqual(result["busiest_threads"]["count"], 2)
            self.assertEqual(result["repeated_short"][0]["lines"], [1, 2])

    def test_echoes_never_expose_the_match(self):
        items = [dict(role="user", thread=str(i), text=text, at=f"2002-01-01T00:0{i}:00Z")
                 for i, text in enumerate(["secret ticket", "secret train", "secret ticket",
                                            "https://secret.invalid"])]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "secret.jsonl"
            path.write_text("\n".join(json.dumps(r) for r in items))
            result = self.analyze(path)
            self.assertEqual([pair["lines"] for pair in result["echoes"]], [[1, 2], [2, 3]])

    def test_length_reset_and_prefix(self):
        rows = [dict(role="user", thread="secret", text=text, at=f"2002-01-01T00:{minute:02d}:00Z")
                for text, minute in [("x", 0), ("xy", 1), ("xyz", 16), ("xyzz", 16), ("zzzzz", 17)]]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "secret.jsonl"
            path.write_text("\n".join(json.dumps(r) for r in rows))
            result = self.analyze(path, "--cue", "x")
            self.assertIsNone(result["growing_run"])
            self.assertEqual(result["opening_cue"]["starts"], 4)
            self.assertEqual(result["opening_cue"]["standalone"], 1)
            self.assertEqual(result["counts"]["tied_sends"], 1)


if __name__ == "__main__":
    unittest.main()
