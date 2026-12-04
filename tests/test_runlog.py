from pathlib import Path

import pytest

from cocmacro import runlog


def test_write_log_appends_timestamped_lines_and_swallows_oserror(tmp_path, monkeypatch):
    runlog.write_log(tmp_path, 1, "primer mensaje")
    runlog.write_log(tmp_path, 1, "segundo mensaje")

    log_file = tmp_path / "logs" / "account_1.log"
    lines = log_file.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert lines[0].endswith("primer mensaje")
    assert lines[1].endswith("segundo mensaje")
    # Timestamp prefix precedes the message
    assert len(lines[0]) > len("primer mensaje")

    def fail_open(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(Path, "open", fail_open)
    runlog.write_log(tmp_path, 1, "no debe fallar")


def test_write_log_rotates_and_keeps_at_most_three_backups(tmp_path):
    for i in range(25):
        runlog.write_log(tmp_path, 2, f"linea {i:02d} con relleno suficiente", max_bytes=80, backups=3)

    logs_dir = tmp_path / "logs"
    files = {p.name for p in logs_dir.iterdir()}
    assert "account_2.log" in files
    backups = sorted(name for name in files if name.startswith("account_2.log."))
    assert backups == ["account_2.log.1", "account_2.log.2", "account_2.log.3"]
    assert not (logs_dir / "account_2.log.4").exists()


@pytest.mark.parametrize(
    "reasons, expected",
    [
        (["Tiempo agotado (10s)", "Tiempo agotado (20s)"], [("Tiempo agotado (#s)", 2)]),
        (
            ["Error A 1", "Error B 5", "Error A 99", "Error A 3", "Error B 42"],
            [("Error A #", 3), ("Error B #", 2)],
        ),
    ],
)
def test_count_stuck_normalizes_digits_and_sorts_most_frequent_first(reasons, expected):
    records = [{"reason": r} for r in reasons]
    assert runlog.count_stuck(records) == expected


def test_write_stuck_and_read_stuck_dir_roundtrip_and_swallows_oserror(tmp_path, monkeypatch):
    runlog.write_stuck(tmp_path, 1, "Tiempo agotado (10s)", {"home": "battle 0.20"})
    runlog.write_stuck(tmp_path, 1, "Tiempo agotado (20s)", {"scout": "next 0.10"})

    records = runlog.read_stuck_dir(tmp_path / "logs")
    assert len(records) == 2
    assert records[0]["screens"] == {"home": "battle 0.20"}
    assert "time" in records[0]
    assert runlog.count_stuck(records) == [("Tiempo agotado (#s)", 2)]

    monkeypatch.setattr(Path, "open", lambda *a, **k: (_ for _ in ()).throw(OSError("read-only")))
    runlog.write_stuck(tmp_path, 1, "no debe fallar", {})
