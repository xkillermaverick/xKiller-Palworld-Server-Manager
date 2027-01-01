"""Packs the finished program for every family of Linux.

    .deb                    Debian, Ubuntu, Mint, Pop!_OS and their relatives
    .rpm                    Fedora, Red Hat, Rocky, AlmaLinux, openSUSE, Mageia and their relatives
    .pkg.tar.zst            Arch, Manjaro, EndeavourOS, CachyOS and their relatives
    .AppImage               one file that opens on nearly every other Linux, without installing anything
    -portable.tar.gz        a folder that keeps its settings beside itself

The first three let the system bring the libraries Qt needs. The last two bring the ones that are often missing.
tools/build_app.py calls pack().
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tarfile
import time
from pathlib import Path
from typing import NamedTuple

from building import ARM, BEFORE, FILE, HERE, IDENTITY, MACHINE, NAME, OUT, PACKAGE, PORTABLE, VERSION, WORK, fetch, run

SHORT = PACKAGE.lower()  # The package has to keep its name, or the newer one would be another program beside it.
COMMAND = "xkiller-palworld"
ABOUT = "Runs and looks after a Palworld server"
PAGE = "https://github.com/xkillermaverick/xKiller-Palworld-Server-Manager"
KEEPER = "xKiller Clan <xkillermaverick@users.noreply.github.com>"
# What each family calls this kind of processor.
DEBIAN, OTHERS = ("arm64", "aarch64") if ARM else ("amd64", "x86_64")
# The oldest system Qt was built for.
GLIBC = "2.39" if ARM else "2.34"

# The small program at the start of an AppImage, with the fingerprints its makers publish. Change both together.
RUNTIME = "https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-"
RUNTIME_PRINTS = {
    "x86_64": "2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d",
    "aarch64": "00cbdfcf917cc6c0ff6d3347d59e0ca1f7f45a6df1a428a0d6d8a78664d87444",
}


class Library(NamedTuple):
    """A library the system has to have, and the package it comes in. Fedora and its relatives find it by its name."""

    strDebian: str
    strArch: str
    # Often missing, so the files that install nothing bring it along.
    blnBring: bool = False


# Everything Qt and Python ask for that is not in the download. When Qt asks for more one day, the build says so.
NEEDED = {
    "libEGL.so.1": Library("libegl1", "libglvnd"),
    "libGL.so.1": Library("libgl1", "libglvnd"),
    "libX11.so.6": Library("libx11-6", "libx11"),
    "libX11-xcb.so.1": Library("libx11-xcb1", "libx11"),
    "libbrotlidec.so.1": Library("libbrotli1", "brotli", True),
    "libbrotlicommon.so.1": Library("libbrotli1", "brotli", True),
    "libdbus-1.so.3": Library("libdbus-1-3", "dbus"),
    "libfontconfig.so.1": Library("libfontconfig1", "fontconfig"),
    "libfreetype.so.6": Library("libfreetype6", "freetype2"),
    "libgcc_s.so.1": Library("libgcc-s1", "gcc-libs"),
    "libstdc++.so.6": Library("libstdc++6", "gcc-libs"),
    "libglib-2.0.so.0": Library("libglib2.0-0t64 | libglib2.0-0", "glib2"),
    "libgobject-2.0.so.0": Library("libglib2.0-0t64 | libglib2.0-0", "glib2"),
    "libgio-2.0.so.0": Library("libglib2.0-0t64 | libglib2.0-0", "glib2"),
    "libgthread-2.0.so.0": Library("libglib2.0-0t64 | libglib2.0-0", "glib2"),
    "libgssapi_krb5.so.2": Library("libgssapi-krb5-2", "krb5", True),
    "libxcb.so.1": Library("libxcb1", "libxcb"),
    "libxcb-cursor.so.0": Library("libxcb-cursor0", "xcb-util-cursor", True),
    "libxcb-glx.so.0": Library("libxcb-glx0", "libxcb", True),
    "libxcb-icccm.so.4": Library("libxcb-icccm4", "xcb-util-wm", True),
    "libxcb-image.so.0": Library("libxcb-image0", "xcb-util-image", True),
    "libxcb-keysyms.so.1": Library("libxcb-keysyms1", "xcb-util-keysyms", True),
    "libxcb-randr.so.0": Library("libxcb-randr0", "libxcb", True),
    "libxcb-render-util.so.0": Library("libxcb-render-util0", "xcb-util-renderutil", True),
    "libxcb-render.so.0": Library("libxcb-render0", "libxcb", True),
    "libxcb-shape.so.0": Library("libxcb-shape0", "libxcb", True),
    "libxcb-shm.so.0": Library("libxcb-shm0", "libxcb", True),
    "libxcb-sync.so.1": Library("libxcb-sync1", "libxcb", True),
    "libxcb-util.so.1": Library("libxcb-util1", "xcb-util", True),
    "libxcb-xfixes.so.0": Library("libxcb-xfixes0", "libxcb", True),
    "libxcb-xkb.so.1": Library("libxcb-xkb1", "libxcb", True),
    "libxkbcommon.so.0": Library("libxkbcommon0", "libxkbcommon", True),
    "libxkbcommon-x11.so.0": Library("libxkbcommon-x11-0", "libxkbcommon-x11", True),
    "libz.so.1": Library("zlib1g", "zlib"),
    "libzstd.so.1": Library("libzstd1", "zstd", True),
}
if ARM:
    # Qt for ARM is built with the old way of saving a session too.
    NEEDED |= {
        "libICE.so.6": Library("libice6", "libice", True),
        "libSM.so.6": Library("libsm6", "libsm", True),
    }
# Only desktops with Wayland load these, and such a desktop has them.
WAYLAND = {
    "libwayland-client.so.0": Library("libwayland-client0", "wayland"),
    "libwayland-cursor.so.0": Library("libwayland-cursor0", "wayland"),
    "libwayland-egl.so.1": Library("libwayland-egl1", "wayland"),
}
# The player for video backgrounds asks for these. It is only fetched by people who choose a video: core/extras.py.
VIDEO = {
    "libXext.so.6": Library("libxext6", "libxext"),
    "libXrandr.so.2": Library("libxrandr2", "libxrandr"),
    "libdrm.so.2": Library("libdrm2", "libdrm"),
    "libpulse.so.0": Library("libpulse0", "libpulse"),
    "libva.so.2": Library("libva2", "libva"),
    "libva-drm.so.2": Library("libva-drm2", "libva"),
    "libva-x11.so.2": Library("libva-x11-2", "libva"),
}
# Part of the system itself, and GNOME's own look, which Qt only uses where it is.
_LEFT_OUT = re.compile(
    r"ld-linux.*|lib(c|m|dl|rt|util|resolv|pthread)\.so\..*"
    r"|lib(gtk-3|gdk-3|gdk_pixbuf-2\.0|atk-1\.0|cairo|cairo-gobject|pango-1\.0|pangocairo-1\.0|harfbuzz)\.so\..*"
)


# What the program needs


def _asked_for(pthTop: Path) -> set[str]:
    """The libraries the program asks for and does not have itself."""
    setHere: set[str] = set()
    setAsked: set[str] = set()
    for pthFile in pthTop.rglob("*"):
        if not pthFile.is_file():
            continue
        with pthFile.open("rb") as filData:
            if filData.read(4) != b"\x7fELF":
                continue
        setHere.add(pthFile.name)
        if not pthFile.is_symlink():
            strSaid = subprocess.run(["readelf", "-d", str(pthFile)], capture_output=True, text=True, check=True).stdout
            # A path instead of a name is a library that lies beside it.
            setAsked |= {strName for strName in re.findall(r"\(NEEDED\).*\[(.+)\]", strSaid) if "/" not in strName}
    return {strName for strName in setAsked - setHere if not _LEFT_OUT.fullmatch(strName)}


def _check_needs(pthTop: Path) -> None:
    """Stops when a newer Qt asks for something that no package here mentions."""
    if setNew := _asked_for(pthTop) - NEEDED.keys() - WAYLAND.keys():
        raise SystemExit(f"Something new is needed. Add it to NEEDED in tools/pack_linux.py: {', '.join(sorted(setNew))}")


def _packages(dicLibraries: dict[str, Library], strFamily: str) -> list[str]:
    """The packages with these libraries, each one once."""
    return sorted({getattr(objLibrary, strFamily) for objLibrary in dicLibraries.values()})


def _by_name(dicLibraries: dict[str, Library]) -> list[str]:
    """The libraries the way every system with .rpm files knows them, whatever it calls the package."""
    return [f"{strName}()(64bit)" for strName in sorted(dicLibraries)]


# What is installed


def _entry(strRun: str) -> str:
    """The entry in the app menu."""
    return (
        f"[Desktop Entry]\nType=Application\nName={NAME}\nComment={ABOUT}\nExec={strRun}\n"
        f"Icon={IDENTITY}\nCategories=Utility;\nTerminal=false\nStartupWMClass={IDENTITY}\n"
    )


def _tree(pthShown: Path, strName: str, strPlace: str) -> Path:
    """The files as they will lie on the disk of whoever installs them."""
    pthTree = WORK / strName
    shutil.rmtree(pthTree, ignore_errors=True)
    shutil.copytree(pthShown, pthTree / strPlace / SHORT, symlinks=True)
    for strFolder in ("usr/bin", "usr/share/applications", "usr/share/icons/hicolor/256x256/apps"):
        (pthTree / strFolder).mkdir(parents=True)
    strProgram = f"/{strPlace}/{SHORT}/{NAME}"
    (pthTree / "usr/bin" / COMMAND).symlink_to(strProgram)
    # A service and the start at sign-in can still point at the program under its name from before.
    (pthTree / strPlace / SHORT / BEFORE).symlink_to(NAME)
    shutil.copy2(HERE / "packaging/app.png", pthTree / f"usr/share/icons/hicolor/256x256/apps/{IDENTITY}.png")
    (pthTree / f"usr/share/applications/{IDENTITY}.desktop").write_text(_entry(f'"{strProgram}"'), encoding="utf-8")
    return pthTree


def _size(pthTree: Path) -> int:
    """How much room it takes, in bytes."""
    return sum(pthFile.lstat().st_size for pthFile in pthTree.rglob("*") if pthFile.is_file())


def _fill_in(strFile: str, dicWords: dict[str, str]) -> str:
    """One of the files in the folder packaging, with its gaps filled in."""
    strText = (HERE / "packaging" / strFile).read_text(encoding="utf-8")
    dicAll = {"VERSION": VERSION, "ABOUT": ABOUT, "PAGE": PAGE, "KEEPER": KEEPER, "GLIBC": GLIBC, **dicWords}
    for strMark, strWord in dicAll.items():
        strText = strText.replace(f"@{strMark}@", strWord)
    return strText


def _deb(pthShown: Path, strFile: str) -> None:
    """The package for Debian and its relatives."""
    pthTree = _tree(pthShown, "deb", "opt")
    (pthTree / "DEBIAN").mkdir()
    dicWords = {
        "SIZE": str(_size(pthTree) // 1024),
        "MACHINE": DEBIAN,
        "NEEDS": ", ".join(_packages(NEEDED, "strDebian")),
        "MORE": ", ".join(_packages(WAYLAND | VIDEO, "strDebian")),
    }
    (pthTree / "DEBIAN/control").write_text(_fill_in("control", dicWords), encoding="utf-8")
    run("dpkg-deb", "--root-owner-group", "-Zxz", "--build", pthTree, OUT / f"{strFile}.deb")


def _rpm(pthShown: Path, strFile: str) -> None:
    """The package for Fedora, Red Hat, openSUSE and their relatives.

    It lies in /usr/lib, because the systems of this family that cannot be changed keep /opt for the user.
    """
    pthTree, pthWork = _tree(pthShown, "rpm", "usr/lib"), WORK / "rpmbuild"
    shutil.rmtree(pthWork, ignore_errors=True)
    pthWork.mkdir()
    dicWords = {
        "TREE": str(pthTree),
        "NEEDS": "\n".join(f"Requires: {strName}" for strName in _by_name(NEEDED)),
        "MORE": "\n".join(f"Recommends: {strName}" for strName in _by_name(WAYLAND | VIDEO)),
    }
    (pthWork / "app.spec").write_text(_fill_in("app.spec", dicWords), encoding="utf-8")
    # Its own list of packages, because the one of the system belongs to root.
    lstOwn = ["--define", f"_topdir {pthWork}", "--define", f"_dbpath {pthWork}/known"]
    run("rpmbuild", "-bb", "--quiet", "--target", OTHERS, *lstOwn, pthWork / "app.spec")
    shutil.move(next(pthWork.glob("RPMS/*/*.rpm")), OUT / f"{strFile}.rpm")


def _arch(pthShown: Path, strFile: str) -> None:
    """The package for Arch and its relatives."""
    pthTree = _tree(pthShown, "arch", "opt")
    lstMore = [f"depend = glibc>={GLIBC}", *(f"depend = {strName}" for strName in _packages(NEEDED, "strArch"))]
    lstMore += [f"optdepend = {strName}: a window under Wayland" for strName in _packages(WAYLAND, "strArch")]
    lstMore += [f"optdepend = {strName}: a video as the background" for strName in _packages(VIDEO, "strArch")]
    dicWords = {"DATE": str(int(time.time())), "SIZE": str(_size(pthTree)), "MACHINE": OTHERS, "NEEDS": "\n".join(lstMore)}
    (pthTree / ".PKGINFO").write_text(_fill_in("pkginfo", dicWords), encoding="utf-8")
    tupNobody = ("--uid", "0", "--gid", "0", "--uname", "root", "--gname", "root")
    # A list of every file, so that pacman can say later if one changed.
    strList = "--options=!all,use-set,type,uid,gid,mode,time,size,sha256,link"
    run("bsdtar", *tupNobody, "-czf", ".MTREE", "--format=mtree", strList, ".PKGINFO", "opt", "usr", cwd=pthTree)
    pthTar = WORK / "arch.tar"
    run("bsdtar", *tupNobody, "-cf", pthTar, ".PKGINFO", ".MTREE", "opt", "usr", cwd=pthTree)
    run("zstd", "-19", "-T0", "-q", "-f", "--rm", pthTar, "-o", OUT / f"{strFile}.pkg.tar.zst")


# What needs no installing


def _bring_libraries(pthShown: Path) -> None:
    """Puts the libraries that are often missing in a folder of their own, with their licenses.

    The app only takes one from there when the system has none: src/xkpal/libraries.py.
    """
    strKnown = subprocess.run(["/sbin/ldconfig", "-p"], capture_output=True, text=True, check=True).stdout
    dicPlaces: dict[str, str] = {}
    for strName, strKind, strPlace in re.findall(r"^\s+(\S+) \(([^)]*)\) => (\S+)$", strKnown, re.MULTILINE):
        if "x86-64" in strKind or "AArch64" in strKind:
            dicPlaces.setdefault(strName, strPlace)
    pthTo, pthTexts = pthShown / "libraries", pthShown / "licenses"
    pthTo.mkdir()
    lstWanted = [strName for strName, objLibrary in NEEDED.items() if objLibrary.blnBring]
    setPackages: set[str] = set()
    while lstWanted:
        strName = lstWanted.pop()
        if (pthTo / strName).exists() or _LEFT_OUT.fullmatch(strName):
            continue
        if strName not in dicPlaces:
            raise SystemExit(f"{strName} is not on this computer. Install the package with it before you build.")
        pthFrom = Path(dicPlaces[strName]).resolve()
        shutil.copy2(pthFrom, pthTo / strName)
        strSaid = subprocess.run(["readelf", "-d", str(pthFrom)], capture_output=True, text=True, check=True).stdout
        # What these need themselves comes along too, unless every system has it.
        lstWanted += [strMore for strMore in re.findall(r"\(NEEDED\).*\[(.+)\]", strSaid) if _comes_along(strMore)]
        setPackages.add(_package_of(pthFrom))
    for strPackage in sorted(setPackages):
        shutil.copy2(Path("/usr/share/doc") / strPackage / "copyright", pthTexts / f"{strPackage}.txt")
    with (pthTexts / "READ ME.txt").open("a", encoding="utf-8") as filText:
        filText.write("\nIn the folder libraries, unchanged from Ubuntu: https://packages.ubuntu.com\n")
        filText.writelines(f"{strPackage}: see its file here\n" for strPackage in sorted(setPackages))


def _comes_along(strName: str) -> bool:
    """Says if a library that another one needs has to come along with it."""
    return strName not in NEEDED or NEEDED[strName].blnBring


def _package_of(pthFile: Path) -> str:
    """The package of Debian or Ubuntu a file came with."""
    for strPath in (str(pthFile), str(pthFile).removeprefix("/usr")):
        objDone = subprocess.run(["dpkg", "-S", strPath], capture_output=True, text=True, check=False)
        if not objDone.returncode:
            return objDone.stdout.partition(":")[0]
    raise SystemExit(f"No package has {pthFile}, so its license is not known. Build this on Debian or Ubuntu.")


def _nobody(objItem: tarfile.TarInfo) -> tarfile.TarInfo:
    """The files belong to whoever unpacks them, and not to whoever built them."""
    objItem.uid = objItem.gid = 0
    objItem.uname = objItem.gname = ""
    return objItem


def _portable(pthShown: Path, strFile: str) -> None:
    """The folder that keeps its settings beside itself."""
    pthNote = pthShown / "portable.txt"
    pthNote.write_text(PORTABLE, encoding="utf-8")
    with tarfile.open(OUT / f"{strFile}-portable.tar.gz", "w:gz") as filArchive:
        filArchive.add(pthShown, NAME, filter=_nobody)
    pthNote.unlink()


def _appimage(pthShown: Path, strFile: str) -> None:
    """One file with everything in it. A small program at its start opens the rest like a disk."""
    pthTree, pthDisk, pthDone = WORK / "appimage", WORK / "appimage.squashfs", OUT / f"{strFile}.AppImage"
    shutil.rmtree(pthTree, ignore_errors=True)
    shutil.copytree(pthShown, pthTree / "program", symlinks=True)
    (pthTree / "AppRun").symlink_to(f"program/{NAME}")
    (pthTree / f"{IDENTITY}.desktop").write_text(_entry(COMMAND) + f"X-AppImage-Version={VERSION}\n", encoding="utf-8")
    shutil.copy2(HERE / "packaging/app.png", pthTree / f"{IDENTITY}.png")
    (pthTree / ".DirIcon").symlink_to(f"{IDENTITY}.png")
    pthDisk.unlink(missing_ok=True)
    run("mksquashfs", pthTree, pthDisk, "-root-owned", "-noappend", "-quiet", "-no-progress", "-comp", "zstd", "-b", "1M")
    with pthDone.open("wb") as filTo:
        for pthPart in (fetch(RUNTIME + OTHERS, RUNTIME_PRINTS[OTHERS]), pthDisk):
            with pthPart.open("rb") as filFrom:
                shutil.copyfileobj(filFrom, filTo)
    pthDone.chmod(0o755)
    pthDisk.unlink()


def pack(pthShown: Path) -> None:
    """Makes every file for Linux."""
    strFile = f"{FILE}-{VERSION}-linux-{MACHINE}"
    _check_needs(pthShown)
    for fncPack in (_deb, _rpm, _arch):
        fncPack(pthShown, strFile)
    # From here on the libraries are in it, which nobody needs whose system brings them.
    _bring_libraries(pthShown)
    _portable(pthShown, strFile)
    _appimage(pthShown, strFile)
