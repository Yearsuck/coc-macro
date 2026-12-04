"""Persistent per-account run logs and stuck-event records (no Tk)."""
import json
import re
import threading
import time
from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

LOGS_DIR = "logs"
MAX_BYTES = 1_000_000
BACKUP_COUNT = 3

_lock = threading.Lock()


def account_log_path(data_dir: Path, index: int) -> Path:
    return Path(data_dir) / LOGS_DIR / f"account_{index}.log"


def stuck_log_path(data_dir: Path, index: int) -> Path:
    return Path(data_dir) / LOGS_DIR / f"stuck_{index}.jsonl"


def _rotate(path: Path, backups: int) -> None:
    """Shift existing backups (.1 .. .<backups>) and move `path` to `.1`."""
    if backups < 1:
        path.unlink(missing_ok=True)
        return
    path.with_name(f"{path.name}.{backups}").unlink(missing_ok=True)
    for i in range(backups - 1, 0, -1):
        src = path.with_name(f"{path.name}.{i}")
        dst = path.with_name(f"{path.name}.{i + 1}")
        if src.exists():
            src.replace(dst)
    path.replace(path.with_name(f"{path.name}.1"))


def write_log(data_dir: Path, index: int, msg: str, *,
              max_bytes: int = MAX_BYTES, backups: int = BACKUP_COUNT) -> None:
    """Append a timestamped log line for account `index`, rotating by size. Swallows OSError."""
    clean = str(msg).rstrip("\r\n")
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {clean}\n"
    encoded = line.encode("utf-8", errors="replace")
    path = account_log_path(data_dir, index)
    try:
        with _lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            if max_bytes > 0 and path.exists():
                size = path.stat().st_size
                if size > 0 and size + len(encoded) > max_bytes:
                    _rotate(path, backups)
            with path.open("a", encoding="utf-8") as f:
                f.write(line)
    except OSError:
        pass


def write_stuck(data_dir: Path, index: int, reason: str,
                screens: Mapping[str, str] | None = None) -> None:
    """Append one JSON line describing a stuck event for account `index`. Swallows OSError."""
    record = {
        "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "reason": str(reason),
        "screens": dict(screens or {}),
    }
    line = json.dumps(record, ensure_ascii=False) + "\n"
    path = stuck_log_path(data_dir, index)
    try:
        with _lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as f:
                f.write(line)
    except OSError:
        pass


def normalize_reason(reason: str) -> str:
    """Replace digit runs with `#` so reasons differing only in numbers group together."""
    return re.sub(r"\d+", "#", str(reason))


def count_stuck(records: Iterable[Mapping[str, Any] | str]) -> list[tuple[str, int]]:
    """Pure counter: group stuck records by digit-normalised reason, most frequent first."""
    counts: Counter[str] = Counter()
    for item in records:
        if isinstance(item, Mapping):
            reason = item.get("reason")
        elif isinstance(item, str):
            text = item.strip()
            if not text:
                continue
            if text.startswith("{"):
                try:
                    parsed = json.loads(text)
                except json.JSONDecodeError:
                    continue
                reason = parsed.get("reason") if isinstance(parsed, Mapping) else None
            else:
                reason = text
        else:
            continue
        if reason:
            counts[normalize_reason(str(reason))] += 1
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))


def read_stuck_dir(logs_dir: Path) -> list[dict[str, Any]]:
    """Read all `stuck_*.jsonl` records from `logs_dir`, skipping blank or malformed lines."""
    folder = Path(logs_dir)
    if not folder.is_dir():
        return []
    records: list[dict[str, Any]] = []
    for path in sorted(folder.glob("stuck_*.jsonl")):
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            text = line.strip()
            if not text:
                continue
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                records.append(parsed)
    return records
