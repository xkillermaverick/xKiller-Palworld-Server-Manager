"""Tests for what differs from one Linux to the next: libraries, packages, firewalls and the AppImage."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from xkpal import libraries
from xkpal.core import firewall, packages, paths, steamcmd
from xkpal.core.programs import ProgramError
from xkpal.core.steamcmd import SteamCmd, SteamError
from xkpal.core.tasks import Task

objOnlyLinux = pytest.mark.skipif(sys.platform != "linux", reason="Only for Linux")


# Libraries


def test_spare_libraries_are_only_used_when_the_system_has_none(monkeypatch, tmp_path):
    """Some of them need another one first, so the order they are tried in does not matter."""
    for strName in ("liba.so.1", "libb.so.1", "libhere.so.1", "libnever.so.1"):
        (tmp_path / strName).touch()
    setLoaded = {"libhere.so.1"}

    def opens(strName: str) -> bool:
        """Stands for the loader of the system. The first library needs the second one."""
        strShort = Path(strName).name
        if strShort in setLoaded:
            return True
        if strShort == strName or strShort == "libnever.so.1" or (strShort == "liba.so.1" and "libb.so.1" not in setLoaded):
            return False
        setLoaded.add(strShort)
        return True

    monkeypatch.setattr(libraries, "_opens", opens)
    assert libraries.lend(tmp_path) == ["libb.so.1", "liba.so.1"]
    assert libraries.lend(tmp_path / "nothing") == []


def test_a_missing_library_is_named():
    """Only a problem with a library is explained that way."""
    strProblem = "ImportError: libEGL.so.1: cannot open shared object file: No such file or directory"
    assert libraries.missing(strProblem) == "libEGL.so.1"
    assert libraries.missing("ImportError: no module named PySide6") == ""


# The AppImage


def test_an_appimage_is_known_by_its_own_folder(monkeypatch, tmp_path):
    """The folder inside changes each time, so everything outside points to the one file."""
    pthInside = tmp_path / "mount" / "program"
    monkeypatch.setattr(paths, "finished_folder", lambda: pthInside)
    monkeypatch.setenv("APPIMAGE", str(tmp_path / "Tools" / "Palworld.AppImage"))
    monkeypatch.setenv("APPDIR", str(tmp_path / "another program"))
    assert paths.appimage() is None and paths.program_folder() != tmp_path / "Tools"
    monkeypatch.setenv("APPDIR", str(tmp_path / "mount"))
    assert paths.starter() == tmp_path / "Tools" / "Palworld.AppImage"
    assert paths.program_folder() == tmp_path / "Tools" and not paths.is_portable()
    (tmp_path / "Tools").mkdir()
    (tmp_path / "Tools" / "portable.txt").touch()
    assert paths.default_data_folder() == tmp_path / "Tools" / "data" or os.environ.get("XKPAL_DATA")


# Packages


@objOnlyLinux
@pytest.mark.parametrize(
    ("setTools", "strFirst", "strLast"),
    [
        ({"apt-get"}, "apt-get", "lib32gcc-s1"),
        ({"dnf"}, "dnf", "libgcc.i686"),
        # The tool for the read-only Fedora is on this one, but the system is a normal one.
        ({"dnf", "rpm-ostree"}, "dnf", "libgcc.i686"),
        ({"zypper"}, "zypper", "libgcc_s1-32bit"),
        ({"pacman"}, "pacman", "lib32-gcc-libs"),
        ({"xbps-install"}, "xbps-install", "libgcc-32bit"),
        ({"apk"}, "", ""),
        ({"pacman", "steamos-readonly"}, "", ""),
    ],
)
def test_every_store_is_asked_in_its_own_words(monkeypatch, setTools, strFirst, strLast):
    """A store without the package gives no command, and so does a system that throws packages away."""
    monkeypatch.setattr(packages.shutil, "which", lambda strName: strName if strName in setTools else None)
    tupCommand = packages.STEAM_PARTS.command()
    assert (tupCommand[:1], tupCommand[-1:]) == (((strFirst,), (strLast,)) if strFirst else ((), ()))


@objOnlyLinux
def test_a_read_only_system_has_to_be_restarted(monkeypatch):
    """What was added is not there before that, so going on would only fail."""
    monkeypatch.setattr(packages, "_linux_store", lambda: "rpm-ostree")
    monkeypatch.setattr(packages, "run_long", lambda *_varAll, **_dicMore: (0, "done"))
    monkeypatch.setattr(packages.os, "geteuid", lambda: 0)
    assert packages.PODMAN.command() == ("rpm-ostree", "install", "-y", "--idempotent", "podman")
    assert packages.STEAM_PARTS.command()[-1] == "libgcc.i686"
    with pytest.raises(ProgramError, match="Restart the computer"):
        packages.PODMAN.install(Task("test"))


# SteamCMD


def make_steam(pthFolder: Path, strScript: str) -> SteamCmd:
    """A stand-in for SteamCMD."""
    pthFile = pthFolder / "steamcmd.sh"
    pthFile.write_text(f"#!/bin/sh\n{strScript}\n")
    pthFile.chmod(0o755)
    return SteamCmd(pthFolder)


@objOnlyLinux
def test_32_bit_support_is_added_once_and_then_it_goes_on(monkeypatch, tmp_path):
    """SteamCMD ends with 127 when the system cannot start it."""
    objSteam = make_steam(tmp_path, f'[ -e "{tmp_path}/added" ] && echo fine || exit 127')
    objTask = Task("test")
    with pytest.raises(steamcmd.MissingParts, match="32-bit"):
        objSteam.latest_build(objTask)
    monkeypatch.setattr(steamcmd, "check_space", lambda _objLayout: None)
    monkeypatch.setattr(packages.STEAM_PARTS.__class__, "install", lambda *_varAll: (tmp_path / "added").touch())
    monkeypatch.setattr(packages, "release", lambda: {})
    monkeypatch.setattr(Task, "sleep", lambda *_varAll: None)
    from xkpal.core.layout import ServerLayout

    with pytest.raises(SteamError, match="did not finish"):
        objSteam.install(ServerLayout(tmp_path / "server"), objTask, lambda _strLine: None)
    assert (tmp_path / "added").exists()


@objOnlyLinux
def test_red_hat_10_is_sent_to_a_container(monkeypatch, tmp_path):
    """There is no package that would help, so none is asked for."""
    pthRelease = tmp_path / "os-release"
    pthRelease.write_text('NAME="AlmaLinux"\nPLATFORM_ID="platform:el10"\n')
    monkeypatch.setattr(packages, "_RELEASE", pthRelease)
    with pytest.raises(SteamError, match="container"):
        steamcmd.add_parts(Task("test"))


def test_arch_is_asked_to_turn_its_32_bit_source_on(monkeypatch, tmp_path):
    """A fresh Arch does not know these packages, and what it would say about them helps nobody."""
    pthSources = tmp_path / "pacman.conf"
    pthSources.write_text("[core]\n#[multilib]\n#Include = /etc/pacman.d/mirrorlist\n")
    monkeypatch.setattr(packages, "_PACMAN", pthSources)
    monkeypatch.setattr(packages, "_linux_store", lambda: "pacman")
    monkeypatch.setattr(packages, "release", lambda: {"ID": "arch"})
    with pytest.raises(SteamError, match="multilib"):
        steamcmd.add_parts(Task("test"))
    pthSources.write_text("[core]\n[multilib]\nInclude = /etc/pacman.d/mirrorlist\n")
    assert packages.has_multilib()
    # Every other Linux has nothing to turn on.
    monkeypatch.setattr(packages, "_linux_store", lambda: "dnf")
    pthSources.unlink()
    assert packages.has_multilib()


# Firewalls

FEDORA = (
    "FedoraWorkstation (active)\n  target: default\n  services: dhcpv6-client ssh\n  ports: 1025-65535/udp 1025-65535/tcp\n"
)
SERVER = "public\n  target: default\n  services: ssh\n  ports: 25575/tcp 8211/tcp\n"


@pytest.fixture
def lstAsked(monkeypatch) -> list[list[str]]:
    """Everything the firewall was asked. It is a firewalld that lets only SSH in, until a test changes that."""
    lstAsked: list[list[str]] = []
    dicSays = {"--list-all": SERVER, "--get-default-zone": "public\n"}

    def ask(lstCommand: list[str], dblLimit: float = 15) -> tuple[int, str]:
        """Answers like the real program."""
        lstAsked.append(lstCommand)
        return 0, dicSays.get(lstCommand[-1], "")

    monkeypatch.setattr(firewall, "WINDOWS", False)
    monkeypatch.setattr(firewall, "LINUX", True)
    monkeypatch.setattr(firewall, "_ROUTES", Path("/nothing here"))
    monkeypatch.setattr(firewall, "_ask", ask)
    monkeypatch.setattr(firewall.shutil, "which", lambda strName: strName)
    return lstAsked


def test_ranges_of_ports_are_read():
    """Fedora on a desktop lets every high port in already."""
    assert firewall._lets_in(FEDORA, 8211, "udp")
    assert not firewall._lets_in(FEDORA, 80, "tcp")
    assert firewall._lets_in(SERVER, 8211, "tcp") and not firewall._lets_in(SERVER, 8211, "udp")
    assert firewall._lets_in("trusted\n  target: ACCEPT\n  ports: \n", 8211, "udp")


def test_firewalld_is_changed_for_now_and_for_later(lstAsked):
    """A rule only for now would be gone after the next start of the computer."""
    assert firewall.look(8211) == firewall.Wall("firewalld", False)
    lstAsked.clear()
    firewall.allow(8211)
    lstRules = [lstOne for lstOne in lstAsked if "--add-port=8211/udp" in lstOne]
    assert [lstOne[-1] for lstOne in lstRules] == ["--permanent", "--add-port=8211/udp"]


def test_ufw_does_not_say_what_it_lets_in(lstAsked, monkeypatch, tmp_path):
    """Its rules are for administrators only, and without a window for the password the command is told."""
    (tmp_path / "ufw.conf").write_text("ENABLED=yes\nLOGLEVEL=low\n")
    monkeypatch.setattr(firewall, "_UFW", tmp_path / "ufw.conf")
    monkeypatch.setattr(firewall.shutil, "which", lambda _strName: None)
    monkeypatch.setattr(firewall.os, "geteuid", lambda: 1000, raising=False)
    assert firewall.look(8211) == firewall.Wall("ufw", None)
    firewall.allow(8211)
    assert lstAsked[-1] == ["pkexec", "ufw", "allow", "8211/udp"]
    monkeypatch.setattr(firewall, "_ask", lambda *_varAll, **_dicMore: (127, ""))
    with pytest.raises(firewall.FirewallError, match="sudo ufw allow 8211/udp"):
        firewall.allow(8211)
    (tmp_path / "ufw.conf").write_text("ENABLED=no\n")
    assert firewall.look(8211) is None
