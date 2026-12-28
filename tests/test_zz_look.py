"""A look at one thing on Windows. Goes away again."""

import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest

from xkpal.core.download import download
from xkpal.core.hosting import makers
from xkpal.core.tasks import Task


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_look(tmp_path: Path) -> None:
    """Says who takes Apache away."""
    objRelease = makers.latest(makers.APACHE)
    download(
        objRelease.strUrl, tmp_path / "a.zip", Task("x"), strSha256=objRelease.strSha256, intLimit=10**9,
        dicHeaders=objRelease.dicHeaders, strName="Apache",
    )  # fmt: skip
    print("SAW", objRelease.strVersion, (tmp_path / "a.zip").stat().st_size)
    with zipfile.ZipFile(tmp_path / "a.zip") as filZip:
        filZip.extractall(tmp_path / "out")
    print("SAW", [pthOne.name for pthOne in (tmp_path / "out").iterdir()])
    pthMain = tmp_path / "out" / "Apache24" / "bin" / "httpd.exe"
    for _intTry in range(6):
        print("SAW", pthMain.is_file(), pthMain.exists(), sorted(pthOne.name for pthOne in pthMain.parent.iterdir())[:12])
        time.sleep(1)
    for strAsk in (
        "Get-MpThreatDetection | Format-List Resources,ThreatID,ActionSuccess,InitialDetectionTime",
        "Get-MpThreat | Format-List ThreatName,SeverityID,Resources",
        "Get-MpComputerStatus | Format-List RealTimeProtectionEnabled,AntivirusSignatureVersion",
        "Get-MpPreference | Format-List ExclusionPath,DisableRealtimeMonitoring",
    ):
        objSaid = subprocess.run(["powershell", "-NoProfile", "-Command", strAsk], capture_output=True, text=True)
        for strLine in (objSaid.stdout + objSaid.stderr).splitlines():
            if strLine.strip():
                print("SAW", strLine[:300])
