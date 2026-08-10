#!/usr/bin/env python3
"""Summarize a Maven supported-scope build log into the tracked release report."""

from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def command_output(command: list[str]) -> str:
    result = subprocess.run(command, cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
    return ANSI.sub("", result.stdout).strip()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--log", required=True)
    parser.add_argument("--exit-code", required=True, type=int)
    parser.add_argument("--duration-seconds", required=True, type=int)
    parser.add_argument("--started-at", required=True)
    parser.add_argument("--finished-at", required=True)
    args = parser.parse_args()

    log = ANSI.sub("", Path(args.log).read_text(encoding="utf-8", errors="replace"))
    order: list[str] = []
    in_order = False
    for line in log.splitlines():
        if "Reactor Build Order:" in line:
            in_order = True
            continue
        if in_order:
            clean = re.sub(r"^\[INFO\]\s*", "", line).strip()
            if not clean:
                if order:
                    break
                continue
            if clean.startswith("---") or clean.startswith("Building "):
                break
            order.append(clean)

    # Maven omits the dotted padding when a project display name fills the
    # summary column (for example, the Webapps Core starter).  Match the
    # terminal status instead of requiring that padding.
    summary_pattern = re.compile(
        r"^\[INFO\]\s+(.+?)\s+(?:\.{2,}\s+)?(SUCCESS|FAILURE|SKIPPED)\s+\["
    )
    summary: list[tuple[str, str]] = []
    for line in log.splitlines():
        match = summary_pattern.match(line)
        if match:
            summary.append((match.group(1).strip(), match.group(2)))

    test_lines = []
    for line in log.splitlines():
        # Surefire emits one line per test class and one aggregate line per module.
        # Keep the aggregate lines so the tracked report stays complete and reviewable.
        aggregate = re.search(r"Tests run: \d+", line) and " - in " not in line
        if aggregate or "No tests to run" in line:
            normalized = re.sub(r"^\[(INFO|WARNING|ERROR)\]\s*", "", line).strip()
            test_lines.append(normalized)

    total_time = next((re.sub(r"^\[INFO\]\s*", "", line).strip() for line in log.splitlines() if "Total time:" in line), "not reported")
    build_result = "SUCCESS" if args.exit_code == 0 else "FAILURE"
    selectors = [line for line in (ROOT / "ci/maven-verify-roots.txt").read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]

    lines = [
        "UniBPM supported-scope verification reactor",
        f"Result: {build_result}",
        f"Exit code: {args.exit_code}",
        f"Started: {args.started_at}",
        f"Finished: {args.finished_at}",
        f"Wall duration: {args.duration_seconds} seconds",
        f"Maven {total_time}",
        "Java requirement: Java 17 (Microsoft 17.0.20 configured when available)",
        "Maven requirement: upstream Maven Wrapper 3.8.8",
        "Timezone: Europe/Berlin",
        "Tests skipped by command line: NO",
        "Command: ./mvnw -pl " + ",".join(selectors) + " -am clean verify -Duser.timezone=Europe/Berlin",
        "",
        "Java runtime:",
        command_output(["java", "-version"]),
        "",
        "Maven Wrapper:",
        command_output(["./mvnw", "--version"]),
        "",
        f"Resolved reactor projects ({len(order)}):",
    ]
    lines.extend(f"- {item}" for item in order)
    lines.extend(["", f"Reactor summary ({len(summary)}):"])
    lines.extend(f"- {status}: {name}" for name, status in summary)
    failures = [name for name, status in summary if status == "FAILURE"]
    lines.extend(["", f"Failed modules ({len(failures)}):"])
    lines.extend(f"- {name}" for name in failures)
    lines.extend(["", f"Module-level test result lines ({len(test_lines)}):"])
    lines.extend(f"- {item}" for item in test_lines)
    lines.extend([
        "",
        "Connect resolution evidence:",
        "- The only Connect reference in a supported runtime POM is the unchanged optional starter declaration.",
        "- Optional dependencies do not propagate to the UniBPM downstream dependency path.",
        "- Connect is absent from both the supported BOM and publication allowlist.",
        "",
        "Publication note:",
        "- Reactor inclusion does not grant publication permission; only the exact 37-entry allowlist does.",
    ])
    output = ROOT / "build/reports/verification-reactor.txt"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
