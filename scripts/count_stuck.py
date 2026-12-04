"""Count stuck events in data/logs/stuck_*.jsonl grouped by normalized reason."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cocmacro import paths, runlog  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Count stuck events grouped by normalized reason.")
    parser.add_argument("folder", nargs="?", type=Path, default=None,
                        help="Folder with stuck_*.jsonl files (default: data/logs)")
    args = parser.parse_args(argv)
    folder = args.folder if args.folder is not None else paths.data_dir() / runlog.LOGS_DIR
    records = runlog.read_stuck_dir(folder)
    counts = runlog.count_stuck(records)
    if not counts:
        print(f"No stuck records in {folder}")
        return 0
    for reason, count in counts:
        print(f"{count:4d}  {reason}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
