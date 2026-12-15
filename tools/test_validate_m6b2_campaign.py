import json
import tempfile
import unittest
from pathlib import Path

from validate_m6b2_campaign import validate


SHA = "a" * 40


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def write_scenario(root: Path, name: str, mode: str, revision: str = SHA) -> None:
    scenario = root / name
    raw_runs = []
    for run_index in range(1, 6):
        for runtime in ("threadpool", "epoll"):
            prefix = f"{runtime}-run-{run_index:02d}"
            files = {
                "client_json": f"{prefix}-client.json",
                "server_json": f"{prefix}-server.json",
                "client_log": f"{prefix}-client.log",
                "server_log": f"{prefix}-server.log",
            }
            for filename in files.values():
                (scenario / filename).parent.mkdir(parents=True, exist_ok=True)
                (scenario / filename).write_text("{}\n", encoding="utf-8")
            raw_runs.append(
                {
                    "runtime": runtime,
                    "run_index": run_index,
                    **files,
                }
            )
    write_json(
        scenario / "summary.json",
        {
            "scenario": {"client_mode": mode},
            "raw_runs": raw_runs,
            "runtime_summaries": {
                "threadpool": {
                    "git_revisions": [revision],
                    "median": {"failure_rate": 0.0},
                },
                "epoll": {
                    "git_revisions": [revision],
                    "median": {"failure_rate": 0.0},
                },
            },
        },
    )
    write_json(scenario / "paired-analysis.json", {"pairs": 5})


class CampaignValidatorTests(unittest.TestCase):
    def make_campaign(self, root: Path) -> None:
        (root / "ENVIRONMENT.md").write_text("# environment\n", encoding="utf-8")
        write_json(
            root / "campaign.json",
            {
                "commit_sha": SHA,
                "runs_per_runtime": 5,
                "scenarios": ["keepalive-c8", "connect-c64"],
            },
        )
        write_scenario(root, "keepalive-c8", "keepalive")
        write_scenario(root, "connect-c64", "connect")

    def test_complete_campaign_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_campaign(root)
            report = validate(root)
            self.assertTrue(report["complete"])
            self.assertEqual(report["client_modes_seen"], ["connect", "keepalive"])

    def test_mixed_revision_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_campaign(root)
            write_scenario(root, "connect-c64", "connect", revision="b" * 40)
            report = validate(root)
            self.assertFalse(report["complete"])
            self.assertTrue(any("do not match campaign" in error for error in report["errors"]))


    def test_duplicate_raw_run_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_campaign(root)
            summary = root / "keepalive-c8" / "summary.json"
            data = json.loads(summary.read_text(encoding="utf-8"))
            duplicate = dict(data["raw_runs"][-1])
            duplicate["runtime"] = "threadpool"
            duplicate["run_index"] = 1
            data["raw_runs"][-1] = duplicate
            write_json(summary, data)
            report = validate(root)
            self.assertFalse(report["complete"])
            self.assertTrue(any("duplicate raw run runtime=threadpool run_index=1" in error for error in report["errors"]))

    def test_invalid_runtime_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_campaign(root)
            summary = root / "connect-c64" / "summary.json"
            data = json.loads(summary.read_text(encoding="utf-8"))
            data["raw_runs"][0]["runtime"] = "unknown"
            write_json(summary, data)
            report = validate(root)
            self.assertFalse(report["complete"])
            self.assertTrue(any("invalid runtime 'unknown'" in error for error in report["errors"]))

    def test_unhashable_runtime_is_rejected_without_crashing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_campaign(root)
            summary = root / "connect-c64" / "summary.json"
            data = json.loads(summary.read_text(encoding="utf-8"))
            data["raw_runs"][0]["runtime"] = []
            write_json(summary, data)
            report = validate(root)
            self.assertFalse(report["complete"])
            self.assertTrue(any("invalid runtime []" in error for error in report["errors"]))

    def test_evidence_path_escape_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_campaign(root)
            summary = root / "keepalive-c8" / "summary.json"
            data = json.loads(summary.read_text(encoding="utf-8"))
            data["raw_runs"][0]["client_json"] = "../../outside.json"
            write_json(summary, data)
            report = validate(root)
            self.assertFalse(report["complete"])
            self.assertTrue(any("escapes campaign directory" in error for error in report["errors"]))

    def test_missing_evidence_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_campaign(root)
            summary = root / "connect-c64" / "summary.json"
            data = json.loads(summary.read_text(encoding="utf-8"))
            data["raw_runs"][0]["server_log"] = "missing-server.log"
            write_json(summary, data)
            report = validate(root)
            self.assertFalse(report["complete"])
            self.assertTrue(any("missing server_log" in error for error in report["errors"]))


if __name__ == "__main__":
    unittest.main()
