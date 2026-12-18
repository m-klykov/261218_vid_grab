"""Real-display check that `exclude_from_capture` hides a window from `mss` frames.

Runs in a subprocess because the rest of the suite uses Qt's offscreen platform."""

import subprocess
import sys
import textwrap

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")

_SCRIPT = textwrap.dedent(
    """
    import sys, time
    import mss, numpy as np
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QWidget
    from vidgrab.presentation.views.win32 import exclude_from_capture

    app = QApplication(sys.argv)
    w = QWidget(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
    w.setStyleSheet("background: rgb(255,0,255);")
    dpr = w.screen().devicePixelRatio()
    w.setGeometry(200, 200, 160, 160)
    w.show()

    def settle():
        end = time.time() + 0.5
        while time.time() < end:
            app.processEvents()
            time.sleep(0.01)

    def magenta():
        box = {"left": int(200 * dpr), "top": int(200 * dpr),
               "width": int(160 * dpr), "height": int(160 * dpr)}
        with mss.MSS() as sct:
            shot = np.asarray(sct.grab(box))
        return int(((shot[:, :, 2] == 255) & (shot[:, :, 1] == 0) & (shot[:, :, 0] == 255)).sum())

    settle()
    before = magenta()
    ok = exclude_from_capture(int(w.winId()))
    settle()
    print(before, int(ok), magenta())
    """
)


def test_excluded_window_is_not_in_the_captured_frame() -> None:
    env = {k: v for k, v in __import__("os").environ.items() if k != "QT_QPA_PLATFORM"}
    result = subprocess.run(
        [sys.executable, "-I", "-c", _SCRIPT],
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
    )
    if result.returncode != 0:
        pytest.skip(f"no usable display: {result.stderr.strip()[-200:]}")
    before, supported, after = (int(v) for v in result.stdout.split())
    if before == 0:
        pytest.skip("window not visible to the capture (locked or remote session?)")
    assert supported, "SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE) was refused"
    assert after == 0, f"window still captured: {after} of {before} px"
