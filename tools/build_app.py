"""Builds the finished program for the system this runs on, and the package that updates every copy of the app.

    python tools/build_app.py            the finished program, as an installer and as a portable copy
    python tools/build_app.py --package  only the package with the app itself, and the file about it for the website

Everything is put in the folder "dist". The app stays readable text, and Python and Qt stay the files their makers built.
There is no packer that hides what is inside, so antivirus programs have no reason to complain.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import plistlib
import re
import shutil
import subprocess
import tarfile
import urllib.request
import zipfile
from pathlib import Path

from building import (
    ARM,
    FILE,
    HERE,
    IDENTITY,
    MAC,
    MACHINE,
    NAME,
    OUT,
    PACKAGE,
    PORTABLE,
    SYSTEM,
    VERSION,
    WINDOWS,
    WORK,
    fetch,
    fingerprint,
    run,
)
from signing import sign

# Python as its makers built it, with the fingerprints they publish. Change all of them together.
PYTHON = "3.15.3"
BUILD = "20261215"
WINDOWS_PYTHON = f"https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-"
OTHER_PYTHON = f"https://github.com/astral-sh/python-build-standalone/releases/download/{BUILD}/"
WINDOWS_PRINTS = {
    "amd64": "dbc2e800084e725942726e67cc8d9e65574b3c8287f3f09bb89429a8ac284307",
    "arm64": "03becc99229661c63f8b4794de7f462f1f4514be6f12ed31e38ed92dabea1bda",
}

# The list with which a copy can say if it was changed, and the signature for it. Made here and never kept in the source.
OWN_LIST, OWN_SIGN = "src/xkpal/assets/files.json", "src/xkpal/assets/files.sig"
SPARE = "original.zip"  # the program files once more, for the small program people open

# What the app never uses. Leaving it out makes the download less than half as large.
UNUSED_PYTHON = (
    "Doc", "include", "libs", "tcl", "Tools", "Scripts",
    "Lib/idlelib", "Lib/tkinter", "Lib/turtledemo", "Lib/turtle.py", "Lib/test", "Lib/ensurepip", "Lib/venv",
    "DLLs/_tkinter*", "DLLs/tcl*", "DLLs/tk*", "DLLs/_test*",
) if WINDOWS else (
    "include", "share", "lib/tcl*", "lib/tk*", "lib/itcl*", "lib/thread*", "lib/libtcl*", "lib/libtk*", "lib/pkgconfig",
    "lib/python3.*/idlelib", "lib/python3.*/tkinter", "lib/python3.*/turtledemo", "lib/python3.*/turtle.py",
    "lib/python3.*/test", "lib/python3.*/ensurepip", "lib/python3.*/venv", "lib/python3.*/config-*",
    "lib/python3.*/lib-dynload/_tkinter*", "lib/python3.*/lib-dynload/_test*",
    "bin/idle*", "bin/pip*", "bin/pydoc*", "bin/*-config",
)  # fmt: skip
QT_WORDS = {
    f"qtbase_{strCode}" for strCode in ("de", "es", "fr", "it", "ja", "ko", "pl", "pt_BR", "ru", "tr", "zh_CN", "zh_TW")
}
UNUSED_QT_PARTS = (
    "Quick", "Qml", "Labs", "Designer", "Help", "Lottie", "Sql", "Test", "UiTools", "WaylandCompositor", *(() if MAC else ("Concurrent",)),
    "PrintSupport", "EglFS", "EglFs", "Xml", "OpenGLWidgets", "SvgWidgets",
)  # fmt: skip
UNUSED_QT = (
    "*.pyi", "*.exe", "assistant*", "designer*", "linguist*", "lrelease*", "lupdate*", "qml*", "svgtoqml*", "balsam*",
    "Assistant.app", "Designer.app", "Linguist.app",
    "QtOpenGL.*", "Qt/lib/libQt6WaylandEglCompositor*", "doc", "glue", "include", "lib", "scripts", "typesystems", "metatypes", "resources", "opengl32sw.dll",
    "libpyside6qml*", "pyside6qml*", "Qt/libexec", "Qt/metatypes", "Qt/qml",
    *(strFolder + strPlugin for strFolder in ("plugins/", "Qt/plugins/") for strPlugin in (
        "imageformats/*qpdf*", "platforminputcontexts/*virtualkeyboard*", "designer", "qmltooling", "qmllint", "qmlls", "sqldrivers", "printsupport", "vectorimageformats",
        "egldeviceintegrations", "wayland-graphics-integration-server", "assetimporters", "generic",
        "platforms/*eglfs*", "platforms/*linuxfb*", "platforms/*vkkhr*", "platforms/*vnc*", "platforms/*minimalegl*",
    )),
)  # fmt: skip


# The parts of the finished program


def get_python(pthTop: Path) -> Path:
    """Unpacks Python into the program's folder. Gives the program that runs it."""
    pthPython = pthTop / "python"
    if WINDOWS:
        strKind = "arm64" if ARM else "amd64"
        with zipfile.ZipFile(fetch(f"{WINDOWS_PYTHON}{strKind}.zip", WINDOWS_PRINTS[strKind])) as filArchive:
            filArchive.extractall(pthPython)
        return pthPython / "python.exe"
    strKind = f"{'aarch64' if ARM else 'x86_64'}-{'apple-darwin' if MAC else 'unknown-linux-gnu'}"
    strFile = f"cpython-{PYTHON}%2B{BUILD}-{strKind}-install_only_stripped.tar.gz"
    with urllib.request.urlopen(f"{OTHER_PYTHON}SHA256SUMS", timeout=60) as filList:
        dicPrints = {strLine.split()[1]: strLine.split()[0] for strLine in filList.read().decode().splitlines() if strLine}
    with tarfile.open(fetch(OTHER_PYTHON + strFile, dicPrints[strFile.replace("%2B", "+")])) as filArchive:
        filArchive.extractall(pthTop, filter="data")
    return pthPython / "bin" / "python3"


def remove(pthFolder: Path, tupPatterns: tuple[str, ...]) -> None:
    """Deletes what matches one of the patterns."""
    for strPattern in tupPatterns:
        for pthItem in list(pthFolder.glob(strPattern)):
            if pthItem.is_dir() and not pthItem.is_symlink():
                shutil.rmtree(pthItem)
            else:
                pthItem.unlink(missing_ok=True)


def make_small(pthPython: Path, pthPackages: Path) -> None:
    """Leaves out what the app never uses. The app's own test opens every page afterwards, which shows if too much went."""
    remove(pthPython, UNUSED_PYTHON)
    pthQt = pthPackages / "PySide6"
    remove(pthQt, UNUSED_QT)
    # Qt's own dialogs speak many languages. Those of the app stay.
    for pthWords in [*pthQt.glob("translations/*.qm"), *pthQt.glob("Qt/translations/*.qm")]:
        if pthWords.stem not in QT_WORDS:
            pthWords.unlink()
    for strPart in UNUSED_QT_PARTS:
        remove(pthQt, (f"Qt{strPart}*", f"Qt6{strPart}*", f"Qt/lib/libQt6{strPart}*", f"Qt/lib/Qt{strPart}*"))


def gather_licenses(pthPython: Path, pthPackages: Path, pthTo: Path) -> None:
    """Puts the license of everything that comes along in one folder."""
    pthTo.mkdir()
    for pthFile in (HERE / "packaging" / "licenses").glob("*.txt"):
        shutil.copy2(pthFile, pthTo)
    if not WINDOWS:
        # The parts inside this Python. The one for Windows names its own parts in its license.
        for pthFile in (HERE / "packaging" / "licenses" / "python-parts").iterdir():
            shutil.copy2(pthFile, pthTo / f"Python-{pthFile.name}")
    pthOwn = next(
        pthFile for pthFile in (pthPython / "LICENSE.txt", *pthPython.glob("lib/python3.*/LICENSE.txt")) if pthFile.is_file()
    )
    shutil.copy2(pthOwn, pthTo / "Python.txt")
    lstLines = [
        "The work of others in this download, with the license each one is under.",
        "THIRD-PARTY.md in the folder app says more. Qt and PySide6 are used unchanged under LGPL-3.0: their files are in",
        "python, in the folder PySide6, and may be replaced with your own build of the same version.",
        "Their source: https://download.qt.io/official_releases/QtForPython/",
        "",
    ]
    for pthAbout in sorted(pthPackages.glob("*.dist-info"), key=lambda pthItem: pthItem.name.lower()):
        strAbout = (pthAbout / "METADATA").read_text(encoding="utf-8")
        dicAbout = dict(re.findall(r"^(Name|Version|License-Expression|License): (.+)$", strAbout, re.MULTILINE))
        strLicense = dicAbout.get("License-Expression") or dicAbout.get("License") or ""
        if not strLicense or len(strLicense) > 80:
            strLicense = ", ".join(re.findall(r"^Classifier: License :: (?:OSI Approved :: )?(.+)$", strAbout, re.MULTILINE))
        lstTexts = [
            pthFile
            for pthFile in pthAbout.rglob("*")
            if pthFile.is_file() and re.match(r"(LICEN[SC]E|COPYING|NOTICE|AUTHORS)", pthFile.name, re.IGNORECASE)
        ]
        for pthFile in lstTexts:
            # Some have several files of the same name, in folders that say what each is for.
            strName = "-".join(strPart for strPart in pthFile.relative_to(pthAbout).parts if strPart != "licenses")
            shutil.copy2(pthFile, pthTo / f"{dicAbout['Name']}-{strName.removesuffix('.txt')}.txt")
        lstLines.append(f"{dicAbout['Name']} {dicAbout['Version']}: {strLicense or 'see its file here'}")
    (pthTo / "READ ME.txt").write_text("\n".join(lstLines) + "\n", encoding="utf-8")


def make_starter(pthProgram: Path, pthTop: Path) -> None:
    """Compiles the small program people open. It knows the fingerprints of the program files that lie in the same folder."""
    from xkpal.core.ownfiles import fingerprint as plain_print

    dicFiles = {
        "LIST_PRINT": pthTop / "app" / OWN_LIST,
        "START_PRINT": pthTop / "app/src/start_app.py",
        "SPARE_PRINT": pthTop / SPARE,
        "SIGN_PRINT": pthTop / "app" / OWN_SIGN,
    }
    strPrints = "".join(
        f'#define {strName} "{plain_print(pthFile)}"\n' for strName, pthFile in dicFiles.items() if pthFile.is_file()
    )
    pthPrints = WORK / "prints"
    pthPrints.mkdir(parents=True, exist_ok=True)
    (pthPrints / "prints.h").write_text(strPrints, encoding="utf-8")
    pthSource = HERE / "packaging" / "starter.c"
    pthProgram.parent.mkdir(parents=True, exist_ok=True)
    if not WINDOWS:
        # GCC warns about names that are cut off. That is meant: a cut-off name is not found, and is then left out.
        lstMore = ["-mmacosx-version-min=14.4"] if MAC else ["-Wno-format-truncation", "-ldl"]
        run(
            "cc",
            "-O2",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-include",
            pthPrints / "prints.h",
            "-o",
            pthProgram,
            pthSource,
            *lstMore,
        )
        return
    pthWork = WORK / "starter"
    shutil.rmtree(pthWork, ignore_errors=True)
    pthWork.mkdir(parents=True)
    lstNumbers = [*VERSION.split("."), "0", "0", "0"][:4]
    strAbout = (HERE / "packaging" / "starter.rc").read_text(encoding="utf-8")
    strAbout = strAbout.replace("@NUMBERS@", ",".join(lstNumbers)).replace("@VERSION@", VERSION)
    (pthWork / "starter.rc").write_text(strAbout, encoding="utf-8")
    for pthFile in (HERE / "src/xkpal/assets/images/app.ico", HERE / "packaging/starter.manifest"):
        shutil.copy2(pthFile, pthWork)
    strFinder = os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe")
    strPlace = subprocess.run(
        [strFinder, "-latest", "-products", "*", "-property", "installationPath"], capture_output=True, text=True, check=True
    ).stdout.strip()
    strTools = f'call "{strPlace}\\VC\\Auxiliary\\Build\\vcvarsall.bat" {"arm64" if ARM else "x64"}'
    strBuild = (
        f'cl /nologo /O2 /W4 /WX /MT /guard:cf /FI"{pthPrints / "prints.h"}" /Fe:starter.exe "{pthSource}" starter.res'
    )
    strBuild += " /link /SUBSYSTEM:WINDOWS /DYNAMICBASE /NXCOMPAT /GUARD:CF /MANIFEST:NO shell32.lib user32.lib gdi32.lib gdiplus.lib advapi32.lib"
    (pthWork / "make.cmd").write_text(
        f"@{strTools}\r\nrc /nologo starter.rc || exit /b 1\r\n{strBuild}\r\n", encoding="utf-8"
    )
    run("cmd.exe", "/d", "/c", "make.cmd", cwd=pthWork)
    shutil.copy2(pthWork / "starter.exe", pthProgram)


def build(pthPlace: Path) -> tuple[Path, Path]:
    """Puts the finished program together. Gives the folder or the Mac app people get, and the program in it."""
    pthShown = pthPlace / (f"{NAME}.app" if MAC else NAME)
    shutil.rmtree(pthShown, ignore_errors=True)
    pthTop = pthShown / "Contents" / "Resources" if MAC else pthShown
    pthTop.mkdir(parents=True)
    pthRun = get_python(pthTop)
    if subprocess.run([str(pthRun), "-c", "import pip"], stderr=subprocess.DEVNULL, check=False).returncode:
        run(pthRun, "-m", "ensurepip", stdout=subprocess.DEVNULL)
    run(pthRun, "-m", "pip", "--disable-pip-version-check", "install", "--quiet", "--upgrade", "pip", *needs())
    strPackages = subprocess.run(
        [str(pthRun), "-c", "import site; print(site.getsitepackages()[-1])"], capture_output=True, text=True, check=True
    )
    pthPackages = Path(strPackages.stdout.strip())
    make_small(pthTop / "python", pthPackages)
    copy_app(pthTop / "app")
    make_spare(pthTop)
    gather_licenses(pthTop / "python", pthPackages, pthTop / "licenses")
    # The compiled copies are found by what is in a file and not by its age, so unpacking does not make them useless.
    run(
        pthRun,
        "-m",
        "compileall",
        "-q",
        "-f",
        "--invalidation-mode",
        "unchecked-hash",
        pthPackages.parent,
        stdout=subprocess.DEVNULL,
    )
    # Here changes by hand have to count, so each file is compared when it is opened.
    run(pthRun, "-m", "compileall", "-q", "-f", "--invalidation-mode", "checked-hash", pthTop / "app")
    pthProgram = pthShown / "Contents/MacOS" / NAME if MAC else pthTop / (f"{NAME}.exe" if WINDOWS else NAME)
    make_starter(pthProgram, pthTop)
    if MAC:
        finish_mac_app(pthShown)
    return pthShown, pthProgram


def needs() -> list[str]:
    """The packages the app asks for."""
    from xkpal.start import needs as asked_for

    return asked_for(HERE)


def copy_app(pthTo: Path) -> None:
    """Copies the app itself, without what other tools left behind."""
    from xkpal.core.bundle import KEEPS

    fncSkip = shutil.ignore_patterns("__pycache__", "*.egg-info")
    for strName in KEEPS:
        if (HERE / strName).is_dir():
            shutil.copytree(HERE / strName, pthTo / strName, ignore=fncSkip)
        else:
            shutil.copy2(HERE / strName, pthTo / strName)
    (pthTo / OWN_LIST).write_text(own_list(), encoding="utf-8")
    if strSign := own_sign():
        (pthTo / OWN_SIGN).write_text(strSign, encoding="utf-8")


def make_spare(pthTop: Path) -> None:
    """Keeps the program files a second time. Not packed, so the installer finds out that they are the same and stays small."""
    with zipfile.ZipFile(pthTop / SPARE, "w", zipfile.ZIP_STORED) as filSpare:
        filSpare.write(HERE / "packaging" / "putback.py", "__main__.py")
        for pthFile in sorted((pthTop / "app" / "src").rglob("*")):
            strName = pthFile.relative_to(pthTop / "app").as_posix()
            if pthFile.suffix in (".py", ".pyw", ".js") or strName in (OWN_LIST, OWN_SIGN):
                filSpare.write(pthFile, strName)


def own_sign() -> str:
    """The signature of that list. Without the secret there is none, and this copy takes every update that fits."""
    from xkpal import services
    from xkpal.core.ownfiles import sign_words

    bytSign, bytPublic = sign(sign_words(own_list().encode()))
    if bytSign and bytPublic.hex() not in services.UPDATE_KEYS:
        raise SystemExit("The app does not know this secret. Its public half is missing in UPDATE_KEYS.")
    return base64.b64encode(bytSign).decode()


def own_list() -> str:
    """The fingerprint of every file of the app, with which each copy can say if it was changed."""
    from xkpal.core.ownfiles import fingerprints

    return json.dumps(fingerprints(HERE / "src/xkpal"), indent=1) + "\n"


def check(pthProgram: Path) -> None:
    """Opens every page of the finished program once, the way it will run at people's homes."""
    pthData = WORK / "try"
    shutil.rmtree(pthData, ignore_errors=True)
    dicMore = {"XKPAL_DATA": str(pthData / "data")}
    if not WINDOWS and not MAC and "DISPLAY" not in os.environ:
        dicMore["QT_QPA_PLATFORM"] = "offscreen"
    dicSurroundings = {**os.environ, **dicMore}
    run(pthProgram, "--self-test", pthData / "test", env=dicSurroundings, timeout=300)


# What people download


def zip_up(pthFrom: Path, pthTo: Path, strMore: str = "") -> None:
    """Packs a folder. strMore is one empty file to put in it."""
    pthTo.unlink(missing_ok=True)
    if MAC:
        # Only the Mac's own tool keeps everything a Mac app needs.
        run("ditto", "-c", "-k", "--keepParent", pthFrom, pthTo)
        return
    with zipfile.ZipFile(pthTo, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as filArchive:
        for pthFile in sorted(pthFrom.rglob("*")):
            if pthFile.is_file():
                filArchive.write(pthFile, f"{pthFrom.name}/{pthFile.relative_to(pthFrom).as_posix()}")
        if strMore:
            filArchive.writestr(f"{pthFrom.name}/{strMore}", PORTABLE)


def pack_windows(pthShown: Path) -> None:
    """The portable copy, and the installer, which asks if the user agreement is accepted."""
    from xkpal.core import agreement

    strFile = f"{FILE}-{VERSION}-windows-{MACHINE}"
    zip_up(pthShown, OUT / f"{strFile}-portable.zip", "portable.txt")
    strTool = shutil.which("iscc") or os.path.expandvars(r"%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe")
    pthAgreement = WORK / "agreement.txt"
    pthAgreement.parent.mkdir(parents=True, exist_ok=True)
    # The mark at the beginning tells the installer that these are Unicode letters.
    pthAgreement.write_text(agreement.plain(agreement.read(agreement.TERMS)), encoding="utf-8-sig")
    dicWords = {
        "Version": VERSION,
        "Source": pthShown,
        "Out": OUT,
        "OutName": f"{strFile}-setup",
        "Machine": MACHINE,
        "Agreement": pthAgreement,
        "AgreementVersion": agreement.version(),
    }
    run(strTool, "/Qp", *(f"/D{strName}={varValue}" for strName, varValue in dicWords.items()), HERE / "packaging/setup.iss")


def finish_mac_app(pthShown: Path) -> None:
    """Tells the Mac what this app is, and seals it."""
    dicAbout = {
        "CFBundleIdentifier": f"{IDENTITY}.app",
        "CFBundleName": NAME,
        "CFBundleDisplayName": NAME,
        "CFBundleExecutable": NAME,
        "CFBundleIconFile": "app.icns",
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": VERSION,
        "CFBundleVersion": VERSION,
        "LSMinimumSystemVersion": "14.4",
        "LSApplicationCategoryType": "public.app-category.utilities",
        "NSHighResolutionCapable": True,
        "NSLocalNetworkUsageDescription": "To look after a Palworld server on another computer in your network.",
    }
    (pthShown / "Contents/Info.plist").write_bytes(plistlib.dumps(dicAbout))
    pthSet = WORK / "app.iconset"
    shutil.rmtree(pthSet, ignore_errors=True)
    pthSet.mkdir(parents=True)
    for intSize in (16, 32, 128, 256):
        for intTimes in (1, 2):
            strName = f"icon_{intSize}x{intSize}{'@2x' if intTimes == 2 else ''}.png"
            strDots = str(intSize * intTimes)
            run(
                "sips",
                "-z",
                strDots,
                strDots,
                HERE / "packaging/app.png",
                "--out",
                pthSet / strName,
                stdout=subprocess.DEVNULL,
            )
    run("iconutil", "-c", "icns", pthSet, "-o", pthShown / "Contents/Resources/app.icns")
    # Without a paid certificate the seal has no name on it. A Mac with an Apple processor still wants one.
    run("codesign", "--force", "--deep", "--sign", "-", pthShown)


def pack_mac(pthShown: Path) -> None:
    """A disk image to drag the app from, and a portable copy."""
    strFile = f"{FILE}-{VERSION}-mac-{MACHINE}"
    pthDisk = WORK / "disk"
    shutil.rmtree(pthDisk, ignore_errors=True)
    pthDisk.mkdir(parents=True)
    run("ditto", pthShown, pthDisk / pthShown.name)
    (pthDisk / "Applications").symlink_to("/Applications")
    run("hdiutil", "create", "-volname", NAME, "-srcfolder", pthDisk, "-ov", "-format", "UDZO", OUT / f"{strFile}.dmg")
    pthFolder = WORK / "portable" / NAME
    shutil.rmtree(pthFolder, ignore_errors=True)
    pthFolder.mkdir(parents=True)
    run("ditto", pthShown, pthFolder / pthShown.name)
    (pthFolder / "portable.txt").write_text(PORTABLE, encoding="utf-8")
    zip_up(pthFolder, OUT / f"{strFile}-portable.zip")


def make_package() -> None:
    """The app itself without Python: for people who have Python, and as the update for every kind of copy."""
    from xkpal.core.bundle import KEEPS
    from xkpal.core.free import FREE, usual
    from xkpal.core.ownfiles import code, seal

    pthPackage = OUT / f"{PACKAGE}-{VERSION}.zip"
    lstFiles = ["Launcher.cmd", "Launcher.sh", "Launcher.command", "launch.py", *KEEPS]
    with zipfile.ZipFile(pthPackage, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as filArchive:
        for strName in lstFiles:
            pthFrom = HERE / strName
            for pthFile in sorted(pthFrom.rglob("*")) if pthFrom.is_dir() else [pthFrom]:
                if not pthFile.is_file() or "__pycache__" in pthFile.parts:
                    continue
                objItem = zipfile.ZipInfo.from_file(pthFile, f"{NAME}/{pthFile.relative_to(HERE).as_posix()}")
                objItem.compress_type = zipfile.ZIP_DEFLATED
                if pthFile.suffix in (".sh", ".command"):
                    objItem.external_attr = 0o100755 << 16
                filArchive.writestr(objItem, pthFile.read_bytes())
        filArchive.writestr(f"{NAME}/{OWN_LIST}", own_list())
        if strSign := own_sign():
            filArchive.writestr(f"{NAME}/{OWN_SIGN}", strSign)
    dicAbout = {
        "any": {
            "version": VERSION,
            "file": pthPackage.name,
            "size": pthPackage.stat().st_size,
            "sha256": fingerprint(pthPackage),
            # Every untouched copy of this version tells the website the same. See docs/website-activation.md.
            "seal": seal(json.loads(own_list())),
            "code": code(json.loads(own_list())),
            "notes": newest_notes(),
            "sign": "",
        },
        "free": {strId: strWords[:80] for strId, strWords in FREE.items()},
        # How each of these switches starts, so that a new part never becomes free by accident, or the other way round.
        "usual": usual(),
    }
    dicAbout["any"]["sign"] = signature(dicAbout["any"])
    (OUT / "palworld-manager.json").write_text(json.dumps(dicAbout, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def signature(dicPackage: dict[str, object]) -> str:
    """Signs the package, so that the app takes it from the website. The secret file is in ``UPDATE_SIGNER``, as text.

    Without the secret, for example in somebody's own copy of this project, updates only come from GitHub.
    """
    from xkpal.core.proof import signed_update, update_words

    strSign = base64.b64encode(sign(update_words(dicPackage))[0]).decode()
    if not strSign:
        print("Not signed, because UPDATE_SIGNER is empty. The website cannot hand out this package.")
        return ""
    if not signed_update({**dicPackage, "sign": strSign}):
        raise SystemExit("The app does not know this secret. Its public half is missing in UPDATE_KEYS.")
    return strSign


def newest_notes() -> str:
    """What is new in this version, from the changelog."""
    strAll = (HERE / "src/xkpal/assets/changelog.txt").read_text(encoding="utf-8")
    return re.split(r"^Version .+$", strAll, flags=re.MULTILINE)[1].strip()


def main() -> None:
    """Builds what was asked for."""
    objParser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    objParser.add_argument("--package", action="store_true", help="only the package with the app itself")
    objOptions = objParser.parse_args()
    OUT.mkdir(exist_ok=True)
    if objOptions.package:
        make_package()
    else:
        pthShown, pthProgram = build(WORK)
        check(pthProgram)
        if SYSTEM == "linux":
            from pack_linux import pack as fncPack
        else:
            fncPack = pack_windows if SYSTEM == "windows" else pack_mac
        fncPack(pthShown)
    for pthFile in sorted(OUT.iterdir()):
        print(f"{pthFile.stat().st_size / 1024**2:7.1f} MB  {fingerprint(pthFile)}  {pthFile.name}")


if __name__ == "__main__":
    main()
