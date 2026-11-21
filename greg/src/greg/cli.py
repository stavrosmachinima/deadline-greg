import argparse
import sys
from pathlib import Path

from greg.audit import MIN_TASKS, NotEnoughTasks, card, share, summarize
from greg.transcripts import default_root, load_turns


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="greg", description="Deadline Greg: time your AI agent from its own logs.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    au = sub.add_parser("audit", help="print aggregate timing numbers from your Claude Code transcripts")
    au.add_argument("--share", action="store_true", help="print only an anonymous markdown snippet")
    au.add_argument("--root", type=Path, help="transcripts folder (default: $CLAUDE_CONFIG_DIR/projects or ~/.claude/projects)")
    args = ap.parse_args(argv)

    root = args.root or default_root()
    if not any(root.glob("*/*.jsonl")):
        print(f"Greg found no Claude Code transcripts in {root}.\n"
              "If Claude Code keeps them elsewhere, set CLAUDE_CONFIG_DIR or pass --root.", file=sys.stderr)
        return 1
    try:
        s = summarize(load_turns(root))
    except NotEnoughTasks as e:
        print(f"Greg needs at least {MIN_TASKS} finished tasks to say anything honest. Found {e.n}.\n"
              "Come back after a few more sessions.", file=sys.stderr)
        return 1
    print(share(s) if args.share else card(s))
    return 0


if __name__ == "__main__":
    sys.exit(main())
