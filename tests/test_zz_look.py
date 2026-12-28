"""A look at one thing on Windows. Goes away again."""

import subprocess
import sys
from pathlib import Path

import pytest

from xkpal.core.hosting import kit, makers
from xkpal.core.tasks import Task


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_look(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Says why Apache does not start."""
    monkeypatch.setattr(kit.Kit, "_try", lambda *_tupAll: None)
    for strFolder in ("web", "my web"):
        objKit = kit.Kit(tmp_path / strFolder)
        objKit.install(makers.APACHE, Task("x"))
        pthMain = objKit.file(makers.APACHE)
        print("SAW", pthMain, pthMain.is_file(), pthMain.stat().st_size, len(list(pthMain.parent.iterdir())))
        for lstWords in ([str(pthMain), "-v"], [str(pthMain.rename(pthMain.with_name("web.exe"))), "-v"]):
            try:
                objSaid = subprocess.run(lstWords, capture_output=True, text=True, timeout=20)
                print("SAW", lstWords[0][-12:], objSaid.returncode, objSaid.stdout[:80], objSaid.stderr[:200])
            except OSError as excError:
                print("SAW", lstWords[0][-12:], excError)
    strKey = r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options\httpd.exe"
    print("SAW", subprocess.run(["reg", "query", strKey], capture_output=True, text=True))
