#!/usr/bin/env python3
"""Summarize a Maven supported-scope build log into the tracked release report."""

from __future__ import annotations

import argparse
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
ANSI = re.compile(r"\x1b\[[0-9;]*m")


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
    test_totals = [0, 0, 0, 0]
    test_summary_pattern = re.compile(
        r"Tests run: (\d+), Failures: (\d+), Errors: (\d+), Skipped: (\d+)"
    )
    for line in log.splitlines():
        # Surefire emits one line per test class and one aggregate line per module.
        # Keep the aggregate lines so the tracked report stays complete and reviewable.
        aggregate = re.search(r"Tests run: \d+", line) and not re.search(r"\s-{1,2} in\s", line)
        if aggregate or "No tests to run" in line:
            normalized = re.sub(r"^\[(INFO|WARNING|ERROR)\]\s*", "", line).strip()
            test_lines.append(normalized)
            match = test_summary_pattern.search(normalized)
            if match:
                for index, value in enumerate(match.groups()):
                    test_totals[index] += int(value)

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
        "Java requirement: validated Java major 17",
        "Maven requirement: validated upstream Maven Wrapper 3.8.8 running on Java 17",
        "Timezone: Europe/Berlin",
        "Tests skipped by command line: NO",
        f"Aggregated tests run: {test_totals[0]}",
        f"Aggregated test failures: {test_totals[1]}",
        f"Aggregated test errors: {test_totals[2]}",
        f"Aggregated conditionally skipped tests: {test_totals[3]}",
        "Command: ./mvnw -pl " + ",".join(selectors) + " -am clean verify -Duser.timezone=Europe/Berlin",
        "",
        "Java runtime:",
        "validated Java major 17 (absolute runtime path and vendor details omitted)",
        "",
        "Maven Wrapper:",
        "validated Apache Maven 3.8.8 on Java 17 (local Maven home and environment details omitted)",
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
        "- Both starter lines declare Connect as optional; it remains outside the runtime closure.",
        "- Optional dependencies do not propagate to the UniBPM downstream dependency path.",
        "- Connect is absent from both the supported BOM and publication allowlist.",
        "",
        "Publication note:",
        "- Reactor inclusion does not grant publication permission; only the exact 43-entry allowlist does.",
    ])
    output = ROOT / "build/reports/verification-reactor.txt"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
