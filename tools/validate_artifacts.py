"""Validate task artifacts against the schema and the maturity graph rules.

Usage:  python tools/validate_artifacts.py
Requires: pip install pyyaml jsonschema
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

try:
    import yaml
    from jsonschema import Draft7Validator
except ImportError:
    sys.exit("Missing deps. Run: pip install pyyaml jsonschema")

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "artifacts" / "schema" / "task.schema.json"
TASKS = ROOT / "artifacts" / "tasks"
STAGES = ROOT / "artifacts" / "stages.yaml"

ATTENTION_CAP = 5


def stage_problems(tasks: dict[str, dict]) -> list[str]:
    """Check the declared ladder, which no schema covers.

    stages.yaml is the sort of file a non-programmer might edit, so a mistake
    should fail here rather than as a stack trace in front of a user.
    """
    if not STAGES.exists():
        return ["artifacts/stages.yaml is missing"]

    doc = yaml.safe_load(STAGES.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("stages"), list):
        return ["stages.yaml: expected a mapping with a 'stages' list"]

    problems = []
    seen: set[int] = set()
    for index, entry in enumerate(doc["stages"], 1):
        where = f"stages.yaml entry {index}"
        if not isinstance(entry, dict):
            problems.append(f"{where}: expected a mapping")
            continue
        number = entry.get("number")
        if not isinstance(number, int):
            problems.append(f"{where}: 'number' must be a whole number")
        elif number in seen:
            problems.append(f"{where}: duplicate stage number {number}")
        else:
            seen.add(number)
        if not entry.get("name"):
            problems.append(f"{where}: 'name' is required")

    for task_id, task in sorted(tasks.items()):
        number = task["stage"]["number"]
        if seen and number not in seen:
            problems.append(f"{task_id}: stage {number} is not declared in stages.yaml")

    return problems


def graph_problems(tasks: dict[str, dict]) -> list[str]:
    """Rules the JSON Schema cannot express, because they span files."""
    problems = []

    for task_id, task in sorted(tasks.items()):
        stage = task["stage"]["number"]
        for dep in task.get("prerequisites", []):
            if dep not in tasks:
                problems.append(f"{task_id}: prerequisite '{dep}' does not exist")
                continue
            # An action may depend on an earlier stage, never a later one, or
            # the map would tell someone to go backwards to move forwards.
            dep_stage = tasks[dep]["stage"]["number"]
            if dep_stage > stage:
                problems.append(
                    f"{task_id}: stage {stage} depends on '{dep}' in later stage {dep_stage}"
                )

    # A cycle would leave the planner unable to ever offer a next action.
    visiting: set[str] = set()
    done: set[str] = set()

    def walk(node: str, trail: list[str]) -> None:
        if node in done or node not in tasks:
            return
        if node in visiting:
            problems.append("dependency cycle: " + " -> ".join(trail + [node]))
            return
        visiting.add(node)
        for dep in tasks[node].get("prerequisites", []):
            walk(dep, trail + [node])
        visiting.discard(node)
        done.add(node)

    for task_id in sorted(tasks):
        walk(task_id, [])

    return problems


def main() -> int:
    validator = Draft7Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))
    failed: set[str] = set()
    tasks: dict[str, dict] = {}

    files = sorted(TASKS.glob("*.yaml")) + sorted(TASKS.glob("*.yml"))
    if not files:
        print("No artifacts found.")
        return 1

    for path in files:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        errors = sorted(validator.iter_errors(doc), key=lambda e: list(e.path))
        if errors:
            failed.add(path.name)
            print(f"FAIL {path.name}")
            for err in errors:
                loc = "/".join(str(p) for p in err.path) or "(root)"
                print(f"     {loc}: {err.message}")
            continue

        # The five-minute cap is the premise of the whole model, so fail on it
        # explicitly rather than leaving it as a silent schema bound.
        minutes = doc["effort"]["attention_minutes"]
        if minutes > ATTENTION_CAP:
            failed.add(path.name)
            print(f"FAIL {path.name}")
            print(f"     effort: {minutes} min of attention exceeds the "
                  f"{ATTENTION_CAP} min cap. Split it into smaller actions.")
            continue

        if doc["id"] in tasks:
            failed.add(path.name)
            print(f"FAIL {path.name}")
            print(f"     duplicate id '{doc['id']}'")
            continue

        tasks[doc["id"]] = doc
        print(f"OK   {path.name}")

    problems = graph_problems(tasks) + stage_problems(tasks)
    if problems:
        print("\nGraph problems:")
        for problem in problems:
            print(f"  - {problem}")

    if tasks:
        total = sum(t["effort"]["attention_minutes"] for t in tasks.values())
        longest = max(t["effort"]["attention_minutes"] for t in tasks.values())
        stages = sorted({t["stage"]["number"] for t in tasks.values()})
        print(f"\n{len(files) - len(failed)}/{len(files)} artifacts valid")
        print(f"{len(tasks)} actions | stages {stages} | "
              f"{total} min of attention in total | longest action {longest} min")

    return 1 if failed or problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
