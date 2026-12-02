from __future__ import annotations

import json
from pathlib import Path

from tools.validate_m6b2_campaign import validate


SHA = "a" * 40


def _write_campaign(root: Path) -> None:
    (root / "ENVIRONMENT.md").write_text("# host\n", encoding="utf-8")
    scenarios = ["keepalive-c8", "connect-c8"]
    (root / "campaign.json").write_text(
        json.dumps(
            {
                "commit_sha": SHA,
                "runs_per_runtime": 5,
                "scenarios": scenarios,
            }
        ),
        encoding="utf-8",
    )

    for scenario_name, mode in (
        ("keepalive-c8", "keepalive"),
        ("connect-c8", "connect"),
    ):
        scenario_dir = root / scenario_name
        scenario_dir.mkdir()
        raw_runs = []
        for runtime in ("threadpool", "epoll"):
            for index in range(1, 6):
                prefix = f"{runtime}-run-{index:02d}"
                files = {
                    "client_json": f"{prefix}-client.json",
                    "server_json": f"{prefix}-server.json",
                    "client_log": f"{prefix}-client.log",
                    "server_log": f"{prefix}-server.log",
                }
                for filename in files.values():
                    (scenario_dir / filename).write_text("{}\n", encoding="utf-8")
                raw_runs.append(
                    {
                        "execution_order": len(raw_runs) + 1,
                        "runtime": runtime,
                        "run_index": index,
                        **files,
                    }
                )

        summary = {
            "raw_runs": raw_runs,
            "runtime_summaries": {
                runtime: {
                    "git_revisions": [SHA],
                    "median": {"failure_rate": 0.0},
                }
                for runtime in ("threadpool", "epoll")
            },
            "scenario": {"client_mode": mode},
        }
        (scenario_dir / "summary.json").write_text(
            json.dumps(summary), encoding="utf-8"
        )
        (scenario_dir / "paired-analysis.json").write_text(
            json.dumps({"pairs": 5}), encoding="utf-8"
        )


def test_validator_requires_every_raw_evidence_file(tmp_path: Path) -> None:
    _write_campaign(tmp_path)

    (tmp_path / "keepalive-c8" / "epoll-run-03-server.log").unlink()

    report = validate(tmp_path)

    assert report["complete"] is False
    assert any(
        "epoll-run-03-server.log" in error and "missing server_log" in error
        for error in report["errors"]
    )


def test_validator_rejects_raw_evidence_path_escape(tmp_path: Path) -> None:
    _write_campaign(tmp_path)

    outside = tmp_path.parent / "outside-evidence.log"
    outside.write_text("not part of campaign\n", encoding="utf-8")
    summary_path = tmp_path / "connect-c8" / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary["raw_runs"][0]["server_log"] = "../outside-evidence.log"
    summary_path.write_text(json.dumps(summary), encoding="utf-8")

    report = validate(tmp_path)

    assert report["complete"] is False
    assert any("escapes campaign directory" in error for error in report["errors"])
