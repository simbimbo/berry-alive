#!/bin/bash
# Makes a ready-made card: Raspberry Pi OS with Berry Alive already on it, as one image file.
#
#   sudo tools/make-card.sh FOLDER       needs about 9 GB free there; the result is FOLDER/berry-alive-VERSION.img.xz
#
# Run it on a 64-bit Pi, or another 64-bit ARM Linux, from a clean copy of this repository. That machine itself is not changed.
# The card holds nothing of whoever made it: no Wi-Fi, no password, no key, and remote sign-in is off. The first start asks for the rest.
set -euo pipefail
OS=https://downloads.raspberrypi.com/raspios_arm64/images/raspios_arm64-2026-12-24/2026-12-24-raspios-trixie-arm64.img.xz
SHA=fd98e948713b5484e6a2d42bdffd994af2ddffabff0c0af6178d0792328f9278       # of the unpacked image, from Raspberry Pi's own list
OWNER=berry NAME=berry-alive MORE=1700M
# Part of Raspberry Pi OS, but not ours to hand out: Google's video lock, RealVNC, the photographs behind the desktop, and Raspberry Pi Connect, which names no licence.
# Whoever wants one can add it on the Pi with apt.
CLOSED="libwidevinecdm0 realvnc-vnc-server rpd-wallpaper rpd-wallpaper-trixie rpi-connect-lite"
OPEN="pi-package pi-package-data pi-package-session sense-hat"      # these forgot their licence file, but their source is public
fail() { echo "$1" >&2; exit 1; }
# Past the memory and straight to the disk. A Pi whose own memory card has gigabytes waiting to be written stops answering, and its watchdog restarts it.
write() { dd of="$1" bs=4M iflag=fullblock oflag=direct conv=sparse status=none; }

[ "$(id -u)" = 0 ] || fail "Please run this with sudo."
[ "$(uname -m)" = aarch64 ] || fail "This needs a 64-bit ARM machine, such as a Raspberry Pi."
[ $# = 1 ] && [ -d "$1" ] || fail "Say in which folder to make it."
TO=$(cd "$1" && pwd) SRC=$(cd "$(dirname "$0")/.." && pwd)
VERSION=$(sed -n "s/^VERSION = '\(.*\)'$/\1/p" "$SRC/server/berry_alive.py")
[ -n "$VERSION" ] || fail "Run this from a copy of Berry Alive."
IMG=$TO/berry-alive-$VERSION.img
[ "$(df --output=avail -B1M "$TO" | tail -1)" -gt 9000 ] || fail "There is less than 9 GB free in $TO."

echo "== Raspberry Pi OS"
rm -f "$IMG" "$IMG.xz"
for try in 1 2 3; do
  # Straight from the download into the image file, so it is never on the disk twice
  if curl -fsSL --http1.1 "$OS" | xz -dc -T1 | tee >(sha256sum | cut -d' ' -f1 > "$TO/sum") | write "$IMG"; then
    sleep 1; [ "$(cat "$TO/sum")" != $SHA ] || break
  fi
  echo "The download broke off."; [ $try != 3 ] || fail "It did not work three times. Try later."
done
rm -f "$TO/sum"
truncate -s +$MORE "$IMG"
echo ', +' | sfdisk -q -N 2 "$IMG"

LOOP=$(losetup --find --show --partscan --direct-io=on "$IMG") R=$(mktemp -d)
echo 1 > "/sys/block/${LOOP#/dev/}/bdi/strict_limit"; echo 67108864 > "/sys/block/${LOOP#/dev/}/bdi/max_bytes"       # the same for what is changed inside the image
undo() { set +e; for m in tmp dev/pts dev sys proc boot/firmware ''; do ! mountpoint -q "$R/$m" || umount "$R/$m"; done; rmdir "$R"; losetup -d "$LOOP"; }
trap undo EXIT
udevadm settle
e2fsck -fp "${LOOP}p2" > /dev/null || [ $? -le 1 ]
resize2fs "${LOOP}p2" 2> /dev/null
mount "${LOOP}p2" "$R"; mount "${LOOP}p1" "$R/boot/firmware"
mount -t proc proc "$R/proc"; mount -t sysfs -o ro sys "$R/sys"; mount --bind /dev "$R/dev"; mount --bind /dev/pts "$R/dev/pts"; mount -t tmpfs tmp "$R/tmp"
inside() { chroot "$R" /usr/bin/env -i PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8 HOME=/root DEBIAN_FRONTEND=noninteractive "$@"; }

echo "== The browser"
printf '#!/bin/sh\nexit 101\n' > "$R/usr/sbin/policy-rc.d"; chmod 755 "$R/usr/sbin/policy-rc.d"      # nothing starts in here
mv "$R/etc/resolv.conf" "$TO/resolv.card"; cp -L /etc/resolv.conf "$R/etc/resolv.conf"
inside apt-get -qq update
inside apt-get -y -qq install chromium openssh-client > /dev/null
echo "== Two apps, so that the first tap opens something"
inside apt-get -y -qq --no-install-recommends install tuxpaint frozen-bubble > /dev/null
echo "== Taking out what may not be handed out"
have=$(inside dpkg-query -W -f '${Package}\n')
for p in $CLOSED rpi-connect; do ! grep -qx "$p" <<< "$have" || inside apt-get -y -qq purge "$p" > /dev/null; done
rm -rf "$R"/opt/WidevineCdm "$R"/etc/vnc "$R"/etc/pam.d/vncserver* "$R"/etc/X11/vncserver-virtual* "$R"/usr/lib/systemd/system/vncserver-* "$R"/etc/systemd/system/*.wants/vncserver-*
# Their logo is for their own products. Without this word the Pi starts with a dark screen instead, the same as the setting in raspi-config.
sed -i 's/ splash\b//' "$R/boot/firmware/cmdline.txt"
inside apt-get clean
rm -f "$R/usr/sbin/policy-rc.d" "$R/etc/resolv.conf"; mv "$TO/resolv.card" "$R/etc/resolv.conf"

echo "== The account"
# Raspberry Pi OS's own tool renames its first account and turns off its set-up wizard. It would also write this machine's number into the browser.
mkdir -p "$R/var/lib/userconf-pi"; touch "$R/var/lib/userconf-pi/autologin"
cp "$R/etc/chromium/master_preferences" "$R/tmp/prefs"
inside /usr/lib/userconf-pi/userconf $OWNER ''
cp "$R/tmp/prefs" "$R/etc/chromium/master_preferences"
inside usermod -p '!' $OWNER                            # no password: nobody gets in from elsewhere, and sudo waits until its owner chose one
rm -f "$R"/etc/sudoers.d/010_pi-nopasswd "$R"/etc/ssh/ssh_host_*
echo $NAME > "$R/etc/hostname"; sed -i "s/^127\.0\.1\.1.*/127.0.1.1\t$NAME/" "$R/etc/hosts"
touch "$R/etc/cloud/cloud-init.disabled"
inside systemctl --quiet disable ssh.service 2> /dev/null || true

echo "== Berry Alive $VERSION"
mkdir "$R/tmp/berry-alive"
tar -C "$SRC" --exclude=.git --exclude=state --exclude=__pycache__ --exclude='*.local.md' -c . | tar -C "$R/tmp/berry-alive" --no-same-owner -x
chroot "$R" /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8 SUDO_USER=$OWNER /bin/sh /tmp/berry-alive/install.sh --store --updates --card

echo "== Looking it over"
bad=; no() { echo "  WRONG: $1"; bad=1; }
[ "$(inside passwd -S $OWNER | cut -d' ' -f2)" = L ] || no "the account has a password"
[ -z "$(cut -d: -f2 "$R/etc/shadow" | grep '^\$' || true)" ] || no "some account has a password"
! grep -rqs NOPASSWD "$R/etc/sudoers" "$R/etc/sudoers.d" --exclude=010_wiz-nopasswd || no "sudo works without a password"
[ -z "$(find "$R/home" "$R/root" -name authorized_keys -size +0)" ] || no "somebody can sign in with a key"
! inside systemctl is-enabled --quiet ssh.service || no "remote sign-in is on"
[ -z "$(ls -A "$R/etc/NetworkManager/system-connections")" ] || no "a Wi-Fi network is saved"
! grep -q ieee80211_regdom "$R/boot/firmware/cmdline.txt" || no "a country is already chosen"
[ -z "$(ls "$R"/etc/ssh/ssh_host_* 2> /dev/null || true)" ] || no "it has host keys"
[ ! -s "$R/etc/machine-id" ] || grep -qx uninitialized "$R/etc/machine-id" || no "it has a machine number"
for f in /var/lib/berry-alive-store /var/lib/private/berry-alive /var/lib/berry-alive-update /home/$OWNER/.config/berry-alive-kiosk /etc/xdg/autostart/piwiz.desktop /opt/berry-alive/CLAUDE.local.md; do [ ! -e "$R$f" ] || no "$f is there"; done
for u in berry-alive berry-alive-screen berry-alive-store berry-alive-update berry-alive-first; do inside systemctl is-enabled --quiet $u.service || no "$u does not start"; done
[ "$(head -1 "$R/etc/berry-alive-options")" = $OWNER ] || no "the owner is not $OWNER"
grep -q "^autologin-user=$OWNER" "$R/etc/lightdm/lightdm.conf" || no "the desktop does not open by itself"
[ -x "$R/usr/bin/chromium" ] || no "there is no browser"
for f in tuxpaint frozen-bubble; do [ -e "$R/usr/share/applications/$f.desktop" ] || no "$f is not there"; done
[ -x "$R/usr/local/bin/berry-alive-kiosk" ] && [ -e "$R/etc/xdg/autostart/berry-alive.desktop" ] || no "Berry Alive does not open by itself"
for p in $CLOSED rpi-connect; do [ -z "$(inside dpkg-query -W -f '${Status}' $p 2> /dev/null | grep -v not-installed || true)" ] || no "$p is still there"; done
left=$(find "$R/opt" "$R/usr/share/applications" "$R/usr/lib" "$R/usr/bin" "$R/usr/share/rpd-wallpaper" "$R/etc" \( -iname '*widevine*' -o -iname '*realvnc*' -o -iname 'vncserver*' -o -path '*rpd-wallpaper/*.jpg' \) 2> /dev/null | head -5 || true)
[ -z "$left" ] || no "left behind: $left"
for p in $(inside dpkg-query -W -f '${Package}\n' | sort -u); do
  c=$R/usr/share/doc/$p/copyright
  if [ ! -e "$c" ] && [ ! -L "$c" ]; then case " $OPEN " in *" $p "*) ;; *) no "$p has no licence file" ;; esac
  elif [ -e "$c" ] && grep -qE '^License: *[Pp]roprietary *$|^ *(REALVNC )?END USER LICENSE AGREEMENT' "$c"; then no "$p may not be handed out"; fi
done
! grep -qw splash "$R/boot/firmware/cmdline.txt" || no "it starts with the Raspberry Pi logo"
grep -qw resize "$R/boot/firmware/cmdline.txt" || no "it would not grow to fill the card"
[ -z "$bad" ] || fail "This card is not safe to give away."
echo "  Good."
rm -rf "$R"/var/log/apt/* "$R"/var/lib/apt/lists/lock "$R"/root/.bash_history
fstrim -v "$R"                                            # so nothing that was taken out is left in the empty space
undo; trap - EXIT
e2=$(losetup --find --show --partscan "$IMG"); udevadm settle; e2fsck -fn "${e2}p2" | tail -1; losetup -d "$e2"

echo "== Packing"
nice xz -T3 -6 -c "$IMG" | write "$IMG.xz"
xz -t "$IMG.xz"; rm "$IMG"
(cd "$TO" && sha256sum "${IMG##*/}.xz" | tee "${IMG##*/}.xz.sha256")
ls -lh "$IMG.xz"
