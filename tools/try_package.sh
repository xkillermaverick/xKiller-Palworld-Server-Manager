#!/bin/sh
# Tries the finished packages on one kind of Linux: install, open, open the AppImage too, and take away.
# Runs as root in a throwaway container, with this project under /here. tools/build_app.py has to have run before.
set -eu
strName=xkiller-palworld-manager
export QT_QPA_PLATFORM=offscreen
# Every family has its own command for a package that lies on the disk.
if command -v apt-get >/dev/null; then
  apt-get update -qq
  strIn="apt-get install -y /here/dist/*.deb" strOut="apt-get remove -y $strName"
elif command -v dnf >/dev/null; then
  strIn="dnf install -y --nogpgcheck /here/dist/*.rpm" strOut="dnf remove -y $strName"
elif command -v zypper >/dev/null; then
  strIn="zypper --non-interactive install --allow-unsigned-rpm /here/dist/*.rpm" strOut="zypper --non-interactive remove $strName"
elif command -v pacman >/dev/null; then
  # Arch wants everything to be equally new.
  pacman -Syu --noconfirm >/dev/null
  strIn="pacman -U --noconfirm /here/dist/*.pkg.tar.zst" strOut="pacman -R --noconfirm $strName"
elif command -v urpmi >/dev/null; then
  urpmi.update -a >/dev/null
  strIn="urpmi --auto --no-verify-rpm /here/dist/*.rpm" strOut="urpme --auto $strName"
else
  strIn="" strOut=""
fi

# Opens a program for a moment and looks at everything in it. What it says is only shown when it does not work.
open_it() {
  if ! "$@" --self-test "$(mktemp -d)" >/tmp/said.txt 2>&1; then
    tail -40 /tmp/said.txt
    echo "FAILED: $1"
    exit 1
  fi
  echo "Opened: $1"
}

if [ -z "$strIn" ]; then echo "FAILED: this script does not know how packages are installed here"; exit 1; fi
$strIn >/tmp/said.txt 2>&1 || {
  tail -40 /tmp/said.txt
  # That Linux has no servers to install from today, which says nothing about this app.
  if grep -q "No URLs in mirrorlist" /tmp/said.txt; then echo "::warning::not tried: this Linux has no download servers today"; exit 0; fi
  echo "FAILED: installing"
  exit 1
}
open_it xkiller-palworld
test -f /usr/share/applications/com.xkillerclan.palworld.desktop

# The AppImage comes second, because an empty container has none of the libraries that every desktop has.
# A container cannot open a file like a disk, so it unpacks itself here.
cp /here/dist/*.AppImage /tmp/xkiller.AppImage
chmod +x /tmp/xkiller.AppImage
export APPIMAGE_EXTRACT_AND_RUN=1
open_it /tmp/xkiller.AppImage

$strOut >/tmp/said.txt 2>&1 || { tail -40 /tmp/said.txt; echo "FAILED: removing"; exit 1; }
for strLeft in /opt/$strName /usr/lib/$strName /usr/bin/xkiller-palworld; do
  if [ -e "$strLeft" ]; then echo "FAILED: $strLeft stayed behind"; exit 1; fi
done
echo "Installed and removed"
