"""Show volunteer coverage over the maturity map.

Usage:
    python tools/coverage.py heatmap          # who covers what, across the map
    python tools/coverage.py helpers <node>   # who could help with one action

Coverage is declared per node. Nobody offers to "fix your computer", and no
entry here implies remote access to anyone's device.

Requires: pip install pyyaml
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    sys.exit("Missing dep. Run: pip install pyyaml")

ROOT = Path(__file__).resolve().parent.parent
TASKS = ROOT / "artifacts" / "tasks"
VOLUNTEERS = ROOT / "artifacts" / "volunteers"

CONFIDENCE_RANK = {"high": 3, "medium": 2, "low": 1}


def load_yaml_dir(path: Path) -> list[dict]:
    docs = []
    for file in sorted(path.glob("*.y*ml")):
        docs.append(yaml.safe_load(file.read_text(encoding="utf-8")))
    return docs


def load_tasks() -> dict[str, dict]:
    return {doc["id"]: doc for doc in load_yaml_dir(TASKS)}


def coverage_index(volunteers: list[dict], tasks: dict[str, dict]) -> dict[str, list[dict]]:
    """Index coverage by node, refusing to silently swallow unknown node ids.

    A stale or misspelled node id would otherwise make a volunteer believe they
    are listed while the node still appears in the "nobody covers this" gap
    list. The gap list is the tool's main output, so a silent wrong gap is the
    worst failure available here.
    """
    index: dict[str, list[dict]] = {}
    unknown: list[str] = []

    for person in volunteers:
        for entry in person.get("covers", []) + person.get("declines", []):
            if entry["node"] not in tasks:
                unknown.append(f"{person['volunteer']}: '{entry['node']}'")

        for entry in person.get("covers", []):
            if entry["node"] not in tasks:
                continue
            index.setdefault(entry["node"], []).append({
                "volunteer": person["volunteer"],
                "display_name": person.get("display_name", person["volunteer"]),
                "confidence": entry.get("confidence", "medium"),
                "how": entry.get("how", []),
                "note": entry.get("note"),
                "scope": person.get("relationship_scope", "known_only"),
                "contact_via": person.get("contact_via"),
            })

    if unknown:
        print("Coverage refers to actions that do not exist:", file=sys.stderr)
        for item in unknown:
            print(f"  - {item}", file=sys.stderr)
        sys.exit("Fix the node ids before trusting this coverage.")

    return index


def bar(count: int, width: int = 10) -> str:
    filled = min(count, width)
    return "#" * filled + "." * (width - filled)


def cmd_heatmap(_: argparse.Namespace) -> int:
    tasks = load_tasks()
    volunteers = load_yaml_dir(VOLUNTEERS)
    index = coverage_index(volunteers, tasks)

    by_stage: dict[int, list[dict]] = {}
    for task in tasks.values():
        by_stage.setdefault(task["stage"]["number"], []).append(task)

    print()
    print("=" * 68)
    print("  VOLUNTEER COVERAGE ACROSS THE MAP")
    print("=" * 68)
    print(f"  {len(volunteers)} volunteer(s) declaring coverage")

    uncovered = []
    for number in sorted(by_stage):
        actions = sorted(by_stage[number], key=lambda t: t["id"])
        print()
        print(f"  STAGE {number}: {actions[0]['stage']['name']}")
        for task in actions:
            helpers = index.get(task["id"], [])
            if not helpers:
                uncovered.append(task)
            sensitive = (task.get("assist") or {}).get("sensitive")
            flag = " (sensitive)" if sensitive else ""
            print(f"    {bar(len(helpers))} {len(helpers):>2}  {task['title']}{flag}")

    if uncovered:
        print()
        print("  NOBODY COVERS THESE YET")
        for task in uncovered:
            print(f"    - {task['id']}: {task['title']}")
        print()
        print("  Gaps are the useful output here. They tell a community exactly")
        print("  what skill to recruit, rather than asking for help in general.")
    print()
    return 0


def cmd_helpers(args: argparse.Namespace) -> int:
    tasks = load_tasks()
    if args.node not in tasks:
        sys.exit(f"Unknown action '{args.node}'. Try: python tools/runner.py list")
    task = tasks[args.node]
    helpers = coverage_index(load_yaml_dir(VOLUNTEERS), tasks).get(args.node, [])
    assist = task.get("assist") or {}

    print()
    print("=" * 68)
    print(f"  HELP WITH: {task['title']}")
    print("=" * 68)
    print(f"  {task['effort']['attention_minutes']} min | "
          f"stage {task['stage']['number']} - {task['stage']['name']}")
    if assist.get("over_the_phone"):
        print("  Can be talked through without anyone touching your device.")
    if assist.get("sensitive"):
        print("  Sensitive: a helper could see account contents or secrets.")
        print("  Prefer someone you already know for this one.")

    if not helpers:
        print()
        print("  No volunteer currently covers this action.")
        print()
        return 0

    print()
    for helper in sorted(helpers, key=lambda h: -CONFIDENCE_RANK.get(h["confidence"], 0)):
        print(f"  {helper['display_name']} ({helper['confidence']} confidence)")
        print(f"      ways: {', '.join(helper['how']) or 'unspecified'}")
        print(f"      scope: {helper['scope']} | contact via {helper['contact_via']}")
        if helper.get("note"):
            print(f"      note: {helper['note']}")
        print()

    print("  Ground rules that apply to every helper listed here:")
    print("    - They contact you only after you ask. Never the other way round.")
    print("    - They never ask for your password or a code sent to you.")
    print("    - They never ask for remote access to your device.")
    print()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Volunteer coverage over the map.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("heatmap", help="coverage across the whole map").set_defaults(
        func=cmd_heatmap
    )
    p_helpers = sub.add_parser("helpers", help="who could help with one action")
    p_helpers.add_argument("node")
    p_helpers.set_defaults(func=cmd_helpers)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
