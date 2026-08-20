"""FDSD artifact runner — prototype.

Executes a task artifact interactively: walks the steps, runs the verify
block, and records a local-only result file.

Design rules (mirroring design/01-task-artifact-spec.md):
  * Nothing leaves the machine. Results are written under state/ only.
  * No automation runs without explicit per-command consent.
  * The run is completable with every automation declined.

Usage:
    python tools/runner.py list
    python tools/runner.py assess --yes             # check state, then next action
    python tools/runner.py next                     # one action, ~5 min
    python tools/runner.py map                      # where you are on the map
    python tools/runner.py show  fdsd.pm.choose
    python tools/runner.py run   fdsd.pm.choose
    python tools/runner.py brief fdsd.pm.choose     # agent-facing
    python tools/runner.py report

Requires: pip install pyyaml
"""
from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import textwrap
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

try:
    import yaml
except ImportError:
    sys.exit("Missing dep. Run: pip install pyyaml")

ROOT = Path(__file__).resolve().parent.parent
TASKS = ROOT / "artifacts" / "tasks"
STAGES = ROOT / "artifacts" / "stages.yaml"
STATE = ROOT / "state"
ASSESSMENT = STATE / "assessment.json"

PLATFORM = {"Windows": "windows", "Darwin": "macos", "Linux": "linux"}.get(
    platform.system(), "unknown"
)

# Consoles are frequently not UTF-8 (cp1251, cp437, ...). Typographic
# characters from the YAML would render as garbage, so fold them to ASCII
# and make any remaining surprise non-fatal.
_TYPO = str.maketrans({
    "\u2014": "-", "\u2013": "-", "\u2019": "'", "\u2018": "'",
    "\u201c": '"', "\u201d": '"', "\u2026": "...", "\u00b7": "|",
    "\u00a0": " ",
})
_print = print


def print(*args, **kwargs):  # noqa: A001 - deliberate shadow, console safety
    _print(*[a.translate(_TYPO) if isinstance(a, str) else a for a in args], **kwargs)


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")


# --------------------------------------------------------------------------
# loading


def load_all() -> dict[str, dict]:
    tasks = {}
    for path in sorted(TASKS.glob("*.y*ml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        tasks[doc["id"]] = doc
    return tasks


def load(task_id: str) -> dict:
    tasks = load_all()
    if task_id not in tasks:
        sys.exit(f"Unknown task '{task_id}'. Try: python tools/runner.py list")
    return tasks[task_id]


def load_stages() -> list[dict]:
    """The declared ladder, including stages nothing has been written for yet.

    Showing an empty stage is honest: it marks a gap in the map rather than
    implying the person has finished.

    Malformed entries are skipped rather than crashing. This file is the sort
    of thing a non-programmer might edit, and a stack trace is a terrible way
    to learn you mistyped a stage number.
    """
    if not STAGES.exists():
        return []
    doc = yaml.safe_load(STAGES.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        return []
    declared = doc.get("stages") or []
    if not isinstance(declared, list):
        return []

    stages = []
    for entry in declared:
        if not isinstance(entry, dict) or not isinstance(entry.get("number"), int):
            continue
        stages.append({
            "number": entry["number"],
            "name": str(entry.get("name", "")),
        })
    return stages


def applies(item: dict, provider: str | None) -> bool:
    """Does this step/check apply to the current platform and chosen provider?"""
    rule = item.get("applies_to") or {}
    if "platform" in rule and rule["platform"] != PLATFORM:
        return False
    if "provider" in rule and provider and rule["provider"] != provider:
        return False
    return True


def task_applies(task: dict) -> bool:
    """Whether a task belongs on this device's posture plan."""
    platforms = (task.get("scope") or {}).get("platforms") or []
    return not platforms or PLATFORM in platforms or "web" in platforms or "offline" in platforms


# --------------------------------------------------------------------------
# small console helpers


def rule(char: str = "-") -> None:
    print(char * 68)


def wrap(text: str, indent: str = "  ") -> str:
    body = " ".join(str(text).split())
    return textwrap.fill(body, width=66, initial_indent=indent, subsequent_indent=indent)


def _input(prompt: str) -> str:
    """input() that degrades to empty string instead of crashing on EOF."""
    try:
        return input(prompt)
    except EOFError:
        print("(no input available)")
        return ""


def ask_yes_no(question: str) -> bool | None:
    """Returns True / False / None (unsure)."""
    while True:
        print()
        print(wrap(question, indent="  "))
        answer = _input("  [y]es / [n]o / [?] not sure > ").strip().lower()
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no"):
            return False
        if answer in ("?", "u", "unsure", ""):
            return None
        print("  Please answer y, n, or ?")


def ask_text(prompt: str) -> str:
    return _input(f"  {prompt} > ").strip()





# --------------------------------------------------------------------------
# automation (always opt-in)


def run_command(kind: str, value: str) -> tuple[int, str]:
    if kind == "open_url":
        cmd = ["powershell", "-NoProfile", "-Command", f"Start-Process '{value}'"] \
            if PLATFORM == "windows" else ["open", value]
    elif kind == "powershell":
        script = f"$ErrorActionPreference = 'Stop'; {value}"
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-Command", script]
    elif kind == "shell":
        cmd = ["bash", "-lc", f"set -euo pipefail; {value}"]
    else:
        return 1, f"(runner cannot execute automation kind '{kind}')"

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except Exception as exc:  # noqa: BLE001 - surface anything to the user
        return 1, f"(failed to run: {exc})"
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def offer_automation(auto: dict) -> None:
    kind = auto.get("kind", "none")
    if kind == "none":
        return
    value = auto.get("value", "")
    label = "OPEN" if kind == "open_url" else "RUN"
    print()
    print(f"  [{label}] {value}")
    if auto.get("requires_admin"):
        print("  NOTE: this action requires administrator rights.")
    if auto.get("destructive"):
        print("  WARNING: this step makes a change that may be hard to undo.")
    if _input("  Let the runner do this for you? [y/N] > ").strip().lower() not in ("y", "yes"):
        print("  Skipped — do it manually.")
        return
    code, out = run_command(kind, value)
    if out:
        print(wrap(out, indent="    "))
    if code != 0:
        print("  (that didn't work — carry on manually)")


# --------------------------------------------------------------------------
# commands


def cmd_list(_: argparse.Namespace) -> int:
    tasks = load_all()
    if not tasks:
        print("No artifacts found.")
        return 1
    by_stage: dict[int, list[dict]] = {}
    for task in tasks.values():
        if task_applies(task):
            by_stage.setdefault(task["stage"]["number"], []).append(task)

    for number in sorted(by_stage):
        actions = sorted(by_stage[number], key=lambda t: -t["priority"]["score"])
        print()
        rule("=")
        print(f"  STAGE {number} - {actions[0]['stage']['name'].upper()}")
        rule("=")
        for task in actions:
            effort = task["effort"]
            modes = ", ".join((task.get("execution") or {}).get("modes") or ["manual"])
            print()
            print(f"  {task['id']}")
            print(f"      {task['title']}")
            print(f"      {effort['attention_minutes']} min | {effort['difficulty']}"
                  f" | priority {task['priority']['score']}")
            print(f"      modes: {modes} | {len(task['verify'])} verification checks")
    print()
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    task = load(args.task_id)
    effort = task["effort"]
    print()
    rule("=")
    print(f"  {task['title']}")
    rule("=")
    print()
    print(wrap(task["why"]))
    print()
    print(f"  Stage {task['stage']['number']} - {task['stage']['name']}")
    print(f"  Your time: {effort['attention_minutes']} min"
          f"   Difficulty: {effort['difficulty']}")
    if effort.get("elapsed_note"):
        print(wrap(effort["elapsed_note"], indent="  "))
    if task.get("prerequisites"):
        print(f"  First: {', '.join(task['prerequisites'])}")
    print()
    print("  STEPS")
    for i, step in enumerate(
        [s for s in task["steps"] if applies(s, args.provider)], 1
    ):
        print(wrap(f"{i}. {step['text']}", indent="  "))
    print()
    print("  HOW YOU'LL KNOW IT WORKED")
    for check in [v for v in task["verify"] if applies(v, args.provider)]:
        print(wrap(f"- {check['description']}", indent="  "))
    print()
    return 0


def cmd_brief(args: argparse.Namespace) -> int:
    """Emit the artifact as a compact JSON brief for an AI agent."""
    task = load(args.task_id)
    provider = args.provider
    print(json.dumps({
        "task": task["id"],
        "title": task["title"],
        "objective": " ".join(task["why"].split()),
        "platform": PLATFORM,
        "provider": provider,
        "priority": task["priority"],
        "stage": task["stage"],
        "attention_minutes": task["effort"]["attention_minutes"],
        "elapsed_note": task["effort"].get("elapsed_note"),
        "execution_modes": (task.get("execution") or {}).get("modes") or ["manual"],
        "assessment": [
            {"check": c["description"], "method": c["method"],
             "prompt": c.get("prompt"), "command": c.get("check"),
             "result": c.get("result"), "requires_admin": c.get("requires_admin", False)}
            for c in task["assessment"] if applies(c, provider)
        ],
        "steps": [s["text"] for s in task["steps"] if applies(s, provider)],
        "verification": [
            {"check": v["description"], "method": v["method"],
             "prompt": v.get("prompt"), "command": v.get("check"),
             "result": v.get("result"), "expect": v.get("expect"),
             "requires_admin": v.get("requires_admin", False)}
            for v in task["verify"] if applies(v, provider)
        ],
        "constraints": [
            "Never ask the user for a password or a second-factor code.",
            "Do not perform destructive actions without explicit confirmation.",
            "Report every verification check as pass, fail, or unknown.",
            "If a step cannot be completed, say so rather than assuming success.",
        ],
    }, indent=2))
    return 0


def choose_provider(task: dict) -> str | None:
    providers = (task.get("scope") or {}).get("providers") or []
    if not providers:
        return None
    print("\n  Which service is this for?")
    for i, name in enumerate(providers, 1):
        print(f"    {i}. {name}")
    print(f"    {len(providers) + 1}. something else")
    raw = ask_text(f"Pick 1-{len(providers) + 1}")
    if raw.isdigit() and 1 <= int(raw) <= len(providers):
        return providers[int(raw) - 1]
    return None


def evaluate_result(output: str, expected: dict) -> bool | None:
    """Compare command output against a machine-comparable expectation.

    Mirrors mSCP's `result:` block. Returns None when we can't decide, which
    falls back to asking the human rather than guessing.
    """
    text = output.strip()
    if "integer" in expected:
        try:
            return int(text.split()[0]) == expected["integer"]
        except (ValueError, IndexError):
            return None
    if "boolean" in expected:
        lowered = text.lower()
        if lowered in ("true", "false"):
            return (lowered == "true") == expected["boolean"]
        return None
    if "string" in expected:
        return text == expected["string"]
    if "not_string" in expected:
        return text != expected["not_string"]
    return None


def run_assessment_check(check: dict, assume_yes: bool) -> dict:
    """Run one read-only posture check and return a structured result."""
    print()
    print(wrap(check["description"], indent="  "))
    automatic = False

    if check["method"] == "script" and check.get("check"):
        print(f"    command: {check['check']}")
        if check.get("requires_admin"):
            print("    note: requires administrator rights")
        preapproved = assume_yes and check.get("safe_to_autorun") is True
        consent = preapproved or _input(
            "    Run this read-only check? [y/N] > "
        ).strip().lower() in ("y", "yes")
        if not consent:
            result = None
        else:
            kind = "powershell" if PLATFORM == "windows" else "shell"
            code, output = run_command(kind, check["check"])
            print(f"    result: {output or '(no output)'}")
            if code != 0:
                print("    -> UNKNOWN (check command failed)")
                result = None
            else:
                result = evaluate_result(output, check.get("result") or {})
                if result is None:
                    print("    -> UNKNOWN (result could not be interpreted)")
                else:
                    automatic = True
                    print(f"    -> {'PASS' if result else 'NEEDS ATTENTION'}")
    elif check["method"] == "manual_confirm":
        if assume_yes:
            # --yes consents to scripts; it must never fabricate a person's
            # answer to a manual question.
            result = None
            print("    -> NEEDS A MANUAL ANSWER")
        else:
            result = ask_yes_no(check.get("prompt", check["description"]))
    else:
        result = None
        print("    -> NEEDS AN AI OR MANUAL REVIEW")

    return {
        "description": check["description"],
        "method": check["method"],
        "automatic": automatic,
        "result": {True: "pass", False: "fail", None: "unknown"}[result],
    }


def parse_timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def latest_runs(usable: Callable[[dict], bool] | None = None) -> dict[str, dict]:
    """Latest run of any outcome for each task, ignoring assessment state.

    `usable` filters records *before* the newest is chosen. Filtering after
    selection would let an unusable newer record hide a valid older one, which
    silently discards work the person already verified.
    """
    latest = {}
    if not STATE.exists():
        return latest
    for path in sorted(STATE.glob("*.json")):
        if path == ASSESSMENT:
            continue
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        task_id = record.get("task")
        timestamp = parse_timestamp(record.get("timestamp"))
        if not task_id or not timestamp:
            continue
        if usable and not usable(record):
            continue
        prior = latest.get(task_id)
        if not prior or timestamp > parse_timestamp(prior["timestamp"]):
            latest[record["task"]] = record
    return latest


def evidence_is_fresh(task: dict, checked: datetime | None) -> bool:
    if not checked:
        return False
    age_seconds = (datetime.now(timezone.utc) - checked).total_seconds()
    if age_seconds < -300:
        return False
    age_days = age_seconds / 86400
    return age_days <= task.get("recheck_after_days", 30)


def load_assessment(path: Path = ASSESSMENT, required: bool = False) -> dict:
    """Load remembered state.

    A missing file is normal on first use, so return an empty assessment
    instead of failing. Someone opening this for the first time should get a
    next action, not an error telling them to run something else first.
    """
    if not path.exists():
        if required:
            sys.exit(f"No assessment file at '{path}'.")
        return {"timestamp": None, "platform": PLATFORM, "tasks": []}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        sys.exit(f"Invalid assessment file '{path}': {exc}")


def assessment_minutes(task: dict) -> int:
    """Rough cost of finding out whether this task is already done.

    Derived from the checks that actually run on this platform, so the plan
    does not promise a two-minute check for a task with eight questions.
    """
    checks = [c for c in task["assessment"] if applies(c, None)]
    return max(1, len(checks))


def build_plan(assessment: dict, include_runs: bool = True) -> list[dict]:
    """Combine posture checks, dependencies, completion state and priority."""
    tasks = load_all()

    def usable_run(record: dict) -> bool:
        task = tasks.get(record.get("task"))
        return bool(
            task
            and record.get("platform") == PLATFORM
            and record.get("task_version") == task["version"]
        )

    runs = latest_runs(usable_run) if include_runs else {}
    assessed = {item["task"]: item for item in assessment.get("tasks", [])}
    assessment_platform_matches = assessment.get("platform") == PLATFORM
    plan = []

    for task_id, task in tasks.items():
        if not task_applies(task):
            continue
        item = assessed.get(task_id, {"status": "unknown", "checks": []})
        candidates = []
        assessment_time = parse_timestamp(
            item.get("timestamp") or assessment.get("timestamp")
        )
        if (
            assessment_platform_matches
            and item.get("task_version") == task["version"]
            and assessment_time
        ):
            candidates.append((
                assessment_time,
                item.get("status", "unknown"),
                item.get("checks") or [],
            ))

        run = runs.get(task_id)
        if run:
            run_time = parse_timestamp(run.get("timestamp"))
            summary = run.get("summary") or {}
            if summary.get("fail", 0) > 0:
                run_status = "needed"
            elif summary.get("unknown", 0) > 0:
                run_status = "unknown"
            else:
                run_status = "complete"
            if run_time:
                candidates.append((run_time, run_status, run.get("checks") or []))

        if candidates:
            evidence_time, status, checks = max(candidates, key=lambda value: value[0])
            if not evidence_is_fresh(task, evidence_time):
                status = "unknown"
        else:
            status, checks = "unknown", []

        plan.append({
            "task": task_id,
            "title": task["title"],
            "status": status,
            "priority": task["priority"]["score"],
            "rationale": task["priority"]["rationale"],
            "stage": task["stage"]["number"],
            "stage_name": task["stage"]["name"],
            "attention_minutes": task["effort"]["attention_minutes"],
            "elapsed_note": task["effort"].get("elapsed_note"),
            "assessment_minutes": assessment_minutes(task),
            "modes": (task.get("execution") or {}).get("modes") or ["manual"],
            "prerequisites": task.get("prerequisites") or [],
            "branch_when": task.get("branch_when"),
            "assist": task.get("assist") or {},
            "checks": checks,
        })

    statuses = {item["task"]: item["status"] for item in plan}
    for item in plan:
        if item["status"] != "complete" and any(
            statuses.get(dep) != "complete" for dep in item["prerequisites"]
        ):
            item["status"] = "blocked"

    # Earlier stages first: the map is a progression, so a stage-2 action never
    # outranks unfinished stage-1 groundwork even with a higher score.
    return sorted(
        plan,
        key=lambda item: (item["stage"], -item["priority"], item["attention_minutes"]),
    )


def action_minutes(item: dict) -> int:
    """What this costs the person right now, whether checking or doing."""
    return (
        item["assessment_minutes"] if item["status"] == "unknown"
        else item["attention_minutes"]
    )


def next_action(plan: list[dict]) -> dict | None:
    ready = [item for item in plan if item["status"] in ("needed", "unknown")]
    return ready[0] if ready else None


def describe_action(item: dict) -> tuple[str, str]:
    """Headline and command for one action."""
    if item["status"] == "unknown":
        return (
            f"Check whether this is already done: {item['title']}",
            f"python tools/runner.py assess --task {item['task']}",
        )
    return item["title"], f"python tools/runner.py run {item['task']}"


def display_next(plan: list[dict]) -> None:
    """One action, with no time-budget question.

    People do not arrive knowing how many free minutes they have. They arrive
    willing to do something small. Every action is capped at five minutes of
    attention, so the only question worth asking is which one comes next.
    """
    item = next_action(plan)
    complete = [i for i in plan if i["status"] == "complete"]
    blocked = [i for i in plan if i["status"] == "blocked"]

    print()
    rule("=")
    print("  DO THIS NEXT")
    rule("=")

    if not item:
        print()
        print(wrap("Nothing is waiting. Everything on your map is either done "
                   "or not due for a recheck yet."))
        print()
        return

    headline, command = describe_action(item)
    print()
    print(wrap(headline))
    print()
    print(f"  Takes: {action_minutes(item)} min of your attention")
    if item["status"] != "unknown" and item.get("elapsed_note"):
        print(wrap(item["elapsed_note"], indent="  "))
    print(f"  Stage {item['stage']}: {item['stage_name']}")
    if item["status"] != "unknown":
        print(f"  Ways to do it: {', '.join(item['modes'])}")
    print()
    print(wrap(f"Why this one: {item['rationale']}"))
    print()
    print(f"  {command}")
    print()
    print(f"  ({len(complete)} done, {len(blocked)} waiting on something else)")
    print()


def stage_order(items: list[dict]) -> list[dict]:
    """Order a stage so prerequisites are listed before what they unlock.

    Sorting purely by priority puts 'turn on 2FA' above 'work out which email',
    which reads as nonsense on a map.
    """
    remaining = {item["task"]: item for item in items}
    placed: list[dict] = []
    seen: set[str] = set()

    def emit(item: dict, trail: set[str]) -> None:
        task_id = item["task"]
        if task_id in seen or task_id in trail:
            return
        for dep in item["prerequisites"]:
            if dep in remaining:
                emit(remaining[dep], trail | {task_id})
        if task_id not in seen:
            seen.add(task_id)
            placed.append(item)

    for item in items:
        emit(item, set())
    return placed


def display_board(plan: list[dict]) -> None:
    """Stages as columns, actions as cells: progression of secure state.

    The layout borrows from attack matrices only as a way of seeing a whole
    landscape at once. The semantics are different: these columns are ordered,
    and position on them means something.
    """
    width = 22
    per_band = 3
    symbols = {"complete": "x", "needed": " ", "unknown": "?", "blocked": "-"}
    current = next_action(plan)

    declared = load_stages()
    by_stage: dict[int, list[dict]] = {}
    for item in plan:
        by_stage.setdefault(item["stage"], []).append(item)
    for stage in declared:
        by_stage.setdefault(stage["number"], [])

    names = {s["number"]: s["name"] for s in declared}
    for item in plan:
        names.setdefault(item["stage"], item["stage_name"])

    numbers = sorted(by_stage)

    print()
    rule("=")
    print("  PROGRESSION OF SECURE STATE")
    rule("=")

    for start in range(0, len(numbers), per_band):
        band = numbers[start:start + per_band]

        headers = []
        counts = []
        for number in band:
            items = by_stage[number]
            done = sum(1 for i in items if i["status"] == "complete")
            headers.append(f"{number}. {names.get(number, '')}"[:width].ljust(width))
            label = f"{done}/{len(items)}" if items else "not written yet"
            counts.append(label.ljust(width))

        print()
        print("  " + " ".join(headers))
        print("  " + " ".join("-" * width for _ in band))
        print("  " + " ".join(counts))
        print()

        columns = []
        for number in band:
            cells = []
            for item in stage_order(by_stage[number]):
                marker = symbols.get(item["status"], " ")
                here = "*" if current and item["task"] == current["task"] else " "
                wrapped = textwrap.wrap(item["title"], width=width - 5) or [""]
                lines = wrapped[:3]
                # Never present a shortened title as if it were the whole one:
                # two stage-3 actions differ only in their tails.
                if len(wrapped) > 3:
                    lines[-1] = lines[-1][: width - 8].rstrip() + "..."
                cell = [f"[{marker}]{here}{lines[0]}"]
                cell.extend(f"    {line}" for line in lines[1:])
                cells.append(cell)
            columns.append(cells)

        # Pad each grid row to a common height so cells stay visually aligned
        # across columns. Without this the rows drift and the grid stops
        # reading as a grid.
        for row in range(max((len(c) for c in columns), default=0)):
            cells = [column[row] if row < len(column) else [] for column in columns]
            height = max(len(cell) for cell in cells)
            for line_no in range(height):
                line = " ".join(
                    (cell[line_no] if line_no < len(cell) else "").ljust(width)
                    for cell in cells
                )
                print("  " + line.rstrip())
            print()

    print()
    print("  [x] done   [ ] to do   [?] not checked   [-] waiting")
    print("  * marks your next action")
    print()
    print(wrap("Columns are ordered. Unlike an attack matrix, position here "
               "means progress: finish a column before reaching past it."))
    print()


def display_map(plan: list[dict]) -> None:
    """The whole graph, so progress is visible rather than implied."""
    symbols = {
        "complete": "[x]",
        "needed": "[ ]",
        "unknown": "[?]",
        "blocked": "[-]",
    }
    current = next_action(plan)

    print()
    rule("=")
    print("  YOUR SECURITY MAP")
    rule("=")

    by_stage: dict[int, list[dict]] = {}
    for item in plan:
        by_stage.setdefault(item["stage"], []).append(item)

    for number in sorted(by_stage):
        items = by_stage[number]
        done = sum(1 for i in items if i["status"] == "complete")
        print()
        print(f"  STAGE {number}: {items[0]['stage_name']}  ({done}/{len(items)} done)")
        for item in stage_order(items):
            marker = symbols.get(item["status"], "[ ]")
            here = "  <- you are here" if current and item["task"] == current["task"] else ""
            print(f"    {marker} {item['title']}{here}")
            if item["status"] == "blocked":
                print(f"        waiting on: {', '.join(item['prerequisites'])}")
            if item.get("branch_when"):
                print(f"        only if: {item['branch_when']['question']}")

    print()
    print("  [x] done   [ ] to do   [?] not checked   [-] waiting on another action")
    print()
    print(wrap("Stages are bands, not a score. Finishing stage 1 matters more "
               "than starting stage 3."))
    print()


def cmd_assess(args: argparse.Namespace) -> int:
    if args.task:
        selected = load(args.task)
        if not task_applies(selected):
            sys.exit(f"Task '{args.task}' does not apply to platform '{PLATFORM}'.")
        tasks = [selected]
    else:
        tasks = [task for task in load_all().values() if task_applies(task)]

    now = datetime.now(timezone.utc).isoformat()
    results_by_id = {}
    if args.task and ASSESSMENT.exists():
        existing = load_assessment()
        if existing.get("platform") == PLATFORM:
            for item in existing.get("tasks", []):
                preserved = dict(item)
                preserved.setdefault("timestamp", existing.get("timestamp"))
                results_by_id[item["task"]] = preserved

    print()
    rule("=")
    print("  QUICK LOCAL SECURITY CHECK")
    rule("=")
    print(wrap("The runner will use read-only checks where possible. Manual "
               "questions may be left unknown. Nothing is uploaded."))

    for task in tasks:
        print()
        rule("-")
        print(f"  {task['title']}")
        checks = [
            run_assessment_check(check, args.yes)
            for check in task["assessment"]
            if applies(check, None)
        ]
        if not checks:
            status = "unknown"
        elif any(check["result"] == "fail" for check in checks):
            status = "needed"
        elif all(check["result"] == "pass" for check in checks):
            status = "complete"
        else:
            status = "unknown"
        results_by_id[task["id"]] = {
            "task": task["id"],
            "task_version": task["version"],
            "timestamp": now,
            "status": status,
            "checks": checks,
        }

    assessment = {
        "schema_version": "0.1.0",
        "timestamp": now,
        "platform": PLATFORM,
        "tasks": list(results_by_id.values()),
    }
    STATE.mkdir(exist_ok=True)
    ASSESSMENT.write_text(json.dumps(assessment, indent=2), encoding="utf-8")
    print(f"\n  Saved locally: {ASSESSMENT.relative_to(ROOT)}")
    display_next(build_plan(assessment))
    return 0


def cmd_next(args: argparse.Namespace) -> int:
    path = Path(args.assessment).resolve() if args.assessment else ASSESSMENT
    display_next(
        build_plan(
            load_assessment(path, required=bool(args.assessment)),
            include_runs=not bool(args.assessment),
        )
    )
    return 0


def cmd_board(args: argparse.Namespace) -> int:
    path = Path(args.assessment).resolve() if args.assessment else ASSESSMENT
    display_board(
        build_plan(
            load_assessment(path, required=bool(args.assessment)),
            include_runs=not bool(args.assessment),
        )
    )
    return 0


def cmd_map(args: argparse.Namespace) -> int:
    path = Path(args.assessment).resolve() if args.assessment else ASSESSMENT
    display_map(
        build_plan(
            load_assessment(path, required=bool(args.assessment)),
            include_runs=not bool(args.assessment),
        )
    )
    return 0


def do_verify(task: dict, provider: str | None) -> list[dict]:
    results = []
    checks = [c for c in task["verify"] if applies(c, provider)]

    print()
    rule("=")
    print("  CHECKING YOUR WORK")
    rule("=")
    print(wrap("This is the part that usually gets skipped. It's the part "
               "that tells you whether you're actually protected."))

    for i, check in enumerate(checks, 1):
        print()
        print(f"  Check {i} of {len(checks)}: {check['description']}")
        automatic = False

        if check["method"] == "script" and check.get("check"):
            print()
            print(f"    command: {check['check']}")
            if check.get("requires_admin"):
                print("    note: this one needs administrator rights to answer.")
            expected = check.get("result")
            print(f"    looking for: {expected or check.get('expect', '(unspecified)')}")
            consent = _input("    Run this read-only check? [y/N] > ").strip().lower()
            if consent in ("y", "yes"):
                kind = "powershell" if PLATFORM == "windows" else "shell"
                code, out = run_command(kind, check["check"])
                print(f"    result: {out or '(no output)'}")
                passed = evaluate_result(out, expected) if code == 0 and expected else None
                if code != 0:
                    print("    -> UNKNOWN (check command failed)")
                elif passed is None:
                    # No machine-comparable expectation, or output we can't
                    # parse. Ask rather than guess.
                    passed = ask_yes_no(
                        f"Does that match what we're looking for "
                        f"({expected or check.get('expect', 'see above')})?"
                    )
                else:
                    automatic = True
                    print(f"    -> {'PASS' if passed else 'FAIL'} (checked automatically)")
            else:
                passed = None
        else:
            passed = ask_yes_no(check.get("prompt", check["description"]))

        results.append({
            "description": check["description"],
            "method": check["method"],
            "automatic": automatic,
            "result": {True: "pass", False: "fail", None: "unknown"}[passed],
        })

        if passed is False and task.get("common_failures"):
            print()
            print("    Things that commonly go wrong here:")
            for failure in task["common_failures"]:
                print(wrap(f"- {failure['symptom']}", indent="    "))
                print(wrap(failure["fix"], indent="      "))

    return results


def unmet_prerequisites(task: dict) -> list[str]:
    prerequisites = task.get("prerequisites") or []
    if not prerequisites:
        return []
    # build_plan tolerates a missing assessment file and consults recorded runs,
    # so someone who only ever uses `run` still gets credit for what they
    # verified rather than being told to go and assess it again.
    statuses = {
        item["task"]: item["status"]
        for item in build_plan(load_assessment())
    }
    return [task_id for task_id in prerequisites if statuses.get(task_id) != "complete"]


def cmd_run(args: argparse.Namespace) -> int:
    task = load(args.task_id)
    unmet = unmet_prerequisites(task)
    if unmet and not args.override_prerequisites:
        missing = ", ".join(unmet)
        sys.exit(
            f"Blocked: complete or reassess prerequisite(s): {missing}\n"
            "Run: python tools/runner.py assess\n"
            "Use --override-prerequisites only if you have verified them another way."
        )
    started = time.monotonic()

    print()
    rule("=")
    print(f"  {task['title']}")
    rule("=")
    print()
    print(wrap(task["why"]))
    print()
    effort = task["effort"]
    print(f"  This takes about {effort['attention_minutes']} minutes of your attention.")
    if effort.get("elapsed_note"):
        print(wrap(effort["elapsed_note"], indent="  "))
    print("  Nothing you enter here leaves this computer.")

    if task.get("prerequisites"):
        print()
        print(f"  Assumes you've already done: {', '.join(task['prerequisites'])}")

    provider = choose_provider(task)

    print()
    rule("=")
    print("  STEPS")
    rule("=")
    for i, step in enumerate([s for s in task["steps"] if applies(s, provider)], 1):
        print()
        print(wrap(f"{i}. {step['text']}", indent="  "))
        auto = step.get("automation")
        if auto and applies(auto, provider):
            offer_automation(auto)
        _input("\n  Press Enter when done (or to skip) ")

    checks = do_verify(task, provider)

    passed = sum(1 for c in checks if c["result"] == "pass")
    failed = sum(1 for c in checks if c["result"] == "fail")
    unknown = sum(1 for c in checks if c["result"] == "unknown")

    print()
    rule("=")
    print(f"  RESULT: {passed} passed, {failed} failed, {unknown} unsure")
    rule("=")
    if failed or unknown:
        print(wrap("Not finished yet — see the checks above. That's useful "
                   "information, not a failure. Run this again when you've "
                   "had another go."))
    else:
        print(wrap("Done, and verified. You now know this is actually in "
                   "place — which means you could walk someone else "
                   "through it."))

    feedback = {}
    if not args.no_feedback:
        print()
        rule("=")
        print("  TWO QUESTIONS (this is the campaign's research bit)")
        rule("=")
        feedback["time_taken_minutes"] = ask_text("Roughly how many minutes did that take?")
        feedback["would_change"] = ask_text("Anything that would have made it easier?")

    record = {
        "task": task["id"],
        "task_version": task["version"],
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "platform": PLATFORM,
        "provider": provider,
        "elapsed_seconds": round(time.monotonic() - started),
        "checks": checks,
        "summary": {"pass": passed, "fail": failed, "unknown": unknown},
        "feedback": feedback,
    }

    STATE.mkdir(exist_ok=True)
    out = STATE / f"{task['id']}.{int(time.time())}.json"
    out.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"\n  Saved locally: {out.relative_to(ROOT)}")
    print("  Nothing was sent anywhere. Share it only if you choose to.")
    return 0


def cmd_report(_: argparse.Namespace) -> int:
    latest = latest_runs()
    if not latest:
        print("\n  No runs recorded yet.\n")
        return 0

    print()
    rule("=")
    print("  YOUR POSTURE (local only)")
    rule("=")
    for task_id, rec in sorted(latest.items()):
        s = rec["summary"]
        status = "verified" if s["fail"] == 0 and s["unknown"] == 0 else "incomplete"
        print(f"\n  {task_id}: {status.upper()}")
        print(f"      {s['pass']} passed, {s['fail']} failed, {s['unknown']} unsure"
              f"  ({rec['timestamp'][:10]})")
        for check in rec["checks"]:
            if check["result"] != "pass":
                print(f"      - {check['result']}: {check['description']}")
    print()
    print(wrap("This report lists what is NOT yet fixed, so treat it as "
               "sensitive. It stays on this machine."))
    print()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Run an FDSD security task artifact.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="list all actions by stage").set_defaults(func=cmd_list)
    p_assess = sub.add_parser(
        "assess", help="check current state, then show the next action"
    )
    p_assess.add_argument(
        "--yes",
        action="store_true",
        help="run checks marked safe_to_autorun without per-check confirmation",
    )
    p_assess.add_argument(
        "--task",
        help="assess one action and merge the result into remembered state",
    )
    p_assess.set_defaults(func=cmd_assess)

    for name, func, helptext in (
        ("next", cmd_next, "show the single next action (no time budget needed)"),
        ("board", cmd_board, "progression of secure state, stages as columns"),
        ("map", cmd_map, "show the whole maturity map and your position on it"),
    ):
        p = sub.add_parser(name, help=helptext)
        p.add_argument(
            "--assessment",
            help="use a specific assessment JSON file instead of local state",
        )
        p.set_defaults(func=func)

    for name, func, helptext in (
        ("show", cmd_show, "print a task as a readable checklist"),
        ("brief", cmd_brief, "emit a JSON brief for an AI agent"),
    ):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("task_id")
        p.add_argument("--provider", default=None,
                       help="narrow to one provider, e.g. gmail")
        p.set_defaults(func=func)

    p_run = sub.add_parser("run", help="walk through a task interactively")
    p_run.add_argument("task_id")
    p_run.add_argument("--no-feedback", action="store_true")
    p_run.add_argument(
        "--override-prerequisites",
        action="store_true",
        help="run despite prerequisites that are not verified complete",
    )
    p_run.set_defaults(func=cmd_run)

    sub.add_parser("report", help="summarise recorded runs").set_defaults(func=cmd_report)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
