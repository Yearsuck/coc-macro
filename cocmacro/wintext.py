"""Text in a picture, read by the OCR that ships with Windows (through PowerShell, so no new dependency).

Only for plain sentences (Clan Games descriptions, button labels): the game's outlined digits are `ocr.py`'s job."""
import base64
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np

SCALE = 2       # the game's small print reads far better at twice the size
TIMEOUT_S = 30
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_SCRIPT = r"""
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and
    $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Wait-Op($op, $type) { $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(-1) | Out-Null; $t.Result }
$null = [Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics,ContentType=WindowsRuntime]
$file = Wait-Op ([Windows.Storage.StorageFile]::GetFileFromPathAsync('__PATH__')) ([Windows.Storage.StorageFile])
$stream = Wait-Op ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$dec = Wait-Op ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bmp = Wait-Op ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if (-not $engine) { exit 3 }
foreach ($line in (Wait-Op ($engine.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])).Lines) {
    $r = ($line.Words | Select-Object -First 1).BoundingRect
    "{0}`t{1}`t{2}" -f [int]$r.X, [int]($r.Y + $r.Height / 2), $line.Text
}
$stream.Dispose()
"""


def parse_output(out: str) -> list[tuple[str, int, int]]:
    """(text, x, y) per line, in the pixels of the picture that was asked about."""
    lines = []
    for row in out.splitlines():
        parts = row.split("\t", 2)
        if len(parts) == 3:
            lines.append((parts[2], int(parts[0]) // SCALE, int(parts[1]) // SCALE))
    return lines


def read_lines(picture: np.ndarray) -> list[tuple[str, int, int]]:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "text.png"
        big = cv2.resize(picture, None, fx=SCALE, fy=SCALE, interpolation=cv2.INTER_CUBIC)
        path.write_bytes(cv2.imencode(".png", big)[1].tobytes())
        script = _SCRIPT.replace("__PATH__", str(path).replace("'", "''"))
        encoded = base64.b64encode(script.encode("utf-16-le")).decode()
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                              capture_output=True, encoding="utf-8", errors="replace", timeout=TIMEOUT_S,
                              creationflags=_NO_WINDOW)
    if done.returncode:
        raise RuntimeError(f"El OCR de Windows fallo ({done.returncode}): instala el idioma espanol con OCR")
    return parse_output(done.stdout)


def read_text(picture: np.ndarray) -> str:
    return " ".join(text for text, _, _ in read_lines(picture))
