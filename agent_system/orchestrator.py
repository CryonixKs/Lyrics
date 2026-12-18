"""Deterministic, zero-API task planner for the Lyrics agent workflow."""
import argparse
import json
import re

AREAS = {
    "audio capture": ("audio", "Inspect the capture backend and device-selection lifecycle.", "Check permission, device-loss, and fallback behavior."),
    "hotkeys": ("hotkeys", "Trace hotkey registration, dispatch, and cleanup.", "Verify conflicts, repeated presses, and shutdown cleanup."),
    "lyrics and sync": ("lyrics", "Inspect lyric lookup, parsing, timestamps, and synchronization.", "Test missing lyrics, malformed timestamps, and track changes."),
    "ui": ("ui", "Identify the affected UI components and preserve the existing visual system.", "Check scaling, focus, responsiveness, and theme compatibility."),
    "updater": ("updater", "Trace version comparison, download validation, and install handoff.", "Verify hashes, interrupted downloads, and rollback/error messaging."),
    "build": ("build", "Inspect PyInstaller configuration and runtime dependencies.", "Verify clean-machine startup and packaged assets."),
    "discord": ("discord", "Inspect announcement workflow and webhook payload handling.", "Ensure secrets stay masked and announcements only run for published releases."),
}

def make_plan(request: str) -> dict:
    clean = re.sub(r"\s+", " ", request).strip()
    if not clean:
        raise ValueError("The request cannot be empty.")
    lowered = clean.lower()
    selected = [v for k, v in AREAS.items() if k in lowered]
    if not selected:
        selected = [
            ("scope", "Inspect the relevant files and reproduce the requested behavior before editing.", "Confirm the expected behavior with a focused regression test."),
            ("implementation", "Propose the smallest change that satisfies the request; avoid unrelated refactors.", "Run targeted tests and inspect the complete diff for regressions."),
        ]
    tasks = [
        "Read the current implementation and reproduce the issue before changing code.",
        *[item[1] for item in selected[:4]],
        "Implement on an isolated feature branch; add or update focused tests.",
        "Open a pull request with reproduction steps, changed files, and test results.",
    ][:8]
    risks = [
        "Do not expose credentials, personal data, audio, or local file contents in logs.",
        *[item[2] for item in selected[:4]],
        "Static CI success is not proof of runtime correctness; human review remains required.",
    ][:8]
    return {"summary": clean, "tasks": tasks, "risks": risks}

def main() -> None:
    parser = argparse.ArgumentParser(description="Create a deterministic Lyrics work plan without paid APIs.")
    parser.add_argument("--request", required=True, help="Task description")
    parser.add_argument("--markdown", action="store_true", help="Print a GitHub Step Summary")
    args = parser.parse_args()
    plan = make_plan(args.request)
    if args.markdown:
        print("## Lyrics Manager plan\n")
        print(f"**Request:** {plan['summary']}\n")
        print("### Tasks")
        for item in plan["tasks"]:
            print(f"- [ ] {item}")
        print("\n### Risks")
        for item in plan["risks"]:
            print(f"- {item}")
        print("\n> Planning only. No code was changed and no PR was opened.")
    else:
        print(json.dumps(plan, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
