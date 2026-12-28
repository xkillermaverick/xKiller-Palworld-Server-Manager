# The package for Fedora, Red Hat, openSUSE and their relatives. tools/pack_linux.py fills in the words between two @.

# The program was built before. It is packed as it is, without a second look by the tools of the system it is built on.
%global debug_package %{nil}
%global __os_install_post %{nil}
%global _build_id_links none
%global _binary_payload w7T0.xzdio

Name: xkiller-palworld-manager
Version: @VERSION@
Release: 1
Summary: @ABOUT@
License: LicenseRef-PolyForm-Noncommercial-1.0.0
URL: @PAGE@
Vendor: @KEEPER@
Packager: @KEEPER@
AutoReqProv: no
Requires: libc.so.6(GLIBC_@GLIBC@)(64bit)
@NEEDS@
@WAYLAND@
Suggests: podman, bubblewrap, wine, clamav

%description
Installs, starts, updates and backs up a Palworld server, on this computer or on another one.
Settings are kept among the files of each user, and stay when this package is removed.

%install
mkdir -p "%{buildroot}"
cp -a "@TREE@/." "%{buildroot}/"

%files
%defattr(-,root,root,-)
/usr/lib/xkiller-palworld-manager
/usr/bin/xkiller-palworld
/usr/share/applications/com.xkillerclan.palworld.desktop
/usr/share/icons/hicolor/256x256/apps/com.xkillerclan.palworld.png
