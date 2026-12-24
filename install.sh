#!/bin/sh
# Installs Berry Alive as a background service. Run it again to update or to change an option.
set -eu

PORT=3141 FOLDERS= ALLOW= LOOK= TERMINAL= SCREEN= STORE= UPDATES= CARD= NEWCODE= NEWPIN= ACTION=install
APP=/opt/berry-alive UNITS=/etc/systemd/system CODE=/etc/berry-alive-terminal RULES=/etc/polkit-1/rules.d/50-berry-alive.rules CLOCK=/etc/NetworkManager/dispatcher.d/50-berry-alive-time
KIOSK=/usr/local/bin/berry-alive-kiosk OPENS=/etc/xdg/autostart/berry-alive.desktop

usage() {
  cat <<TEXT
Usage: sudo ./install.sh [options]

  --port N       web page port (default 3141)
  --folders      also measure private folders, so you can see what fills the disk.
                 Their names become visible to everyone on your network.
  --allow NET    also answer this network, for example a VPN: --allow 100.64.0.0/10
  --screen       for a Pi with its own screen: start apps and downloads, join Wi-Fi, pair a Bluetooth keyboard
                 or mouse, open the terminal app and turn the Pi off, all by touch. There is no code, so anyone who can touch the
                 screen can use your account. Other devices cannot.
  --store        --screen, and an app store: add and remove apps from a fixed list on the Pi's own screen.
                 The first time, you choose a PIN there.
  --new-pin      with --store: forget the PIN, so a new one can be chosen
  --updates      tell you on the Pi's own screen when there is a new version, and install it when you tap Update.
                 Without this, you update by running the installer again.
  --card         for whoever makes a ready-made card: --screen, and the welcome also asks for the country,
                 the keyboard and a first password. Berry Alive also opens full screen with the desktop. Leave it out on a Pi that you set up yourself.
  --terminal     turn on the terminal, on the Pi's own screen. It asks for a code, shown once.
                 Whoever has the code can do everything your account can, sudo included.
  --terminal network   the same, and also for other devices on your network.
                 The page is not encrypted, so only use this on a network you trust.
  --new-code     with --terminal: replace the code
  --look-only    leave out the check-up, terminal, switches and apps, so visitors can start nothing
  --uninstall    remove Berry Alive (keeps its recordings and tells you where they are)
TEXT
}
fail() { echo "$1" >&2; exit 1; }
# This Pi's own addresses on the home network, without the ones that only exist inside it (containers) or on a VPN.
addresses() {
  ip -4 -o addr show up scope global 2>/dev/null |
    awk '$2 !~ /^(docker|podman|br-|veth|virbr|cni|lxc|tun|tap|wg|tailscale|zt)/ { sub("/.*", "", $4); print $4 }'
}

while [ $# -gt 0 ]; do
  case $1 in
    --port) [ $# -gt 1 ] || fail "--port needs a number."; PORT=$2; shift ;;
    --allow) [ $# -gt 1 ] || fail "--allow needs a network, such as 100.64.0.0/10."; ALLOW=$2; shift ;;
    --folders) FOLDERS=1 ;;
    --look-only) LOOK=1 ;;
    --terminal) TERMINAL=screen; if [ "${2:-}" = network ]; then TERMINAL=network; shift; fi ;;
    --screen) SCREEN=1 ;;
    --store) STORE=1; SCREEN=1 ;;
    --updates) UPDATES=1 ;;
    --card) CARD=1; SCREEN=1 ;;
    --new-pin) NEWPIN=1 ;;
    --new-code) NEWCODE=1 ;;
    --uninstall) ACTION=uninstall ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
  esac
  shift
done

[ "$(id -u)" = 0 ] || fail "Please run this with sudo."
command -v systemctl >/dev/null || fail "This installer needs systemd. You can still run: python3 server/berry_alive.py"

if [ $ACTION = uninstall ]; then
  systemctl disable --now berry-alive.service berry-alive-terminal.service berry-alive-screen.service berry-alive-store.service berry-alive-update.service berry-alive-first.service berry-alive-folders.timer 2>/dev/null || true
  rm -f $UNITS/berry-alive.service $UNITS/berry-alive-terminal.service $UNITS/berry-alive-screen.service $UNITS/berry-alive-store.service $UNITS/berry-alive-update.service $UNITS/berry-alive-first.service $UNITS/berry-alive-folders.service $UNITS/berry-alive-folders.timer /etc/default/berry-alive /etc/berry-alive-options
  rm -rf $APP /run/berry-alive-folders /run/berry-alive-terminal /run/berry-alive-desktop /run/berry-alive-store /var/lib/berry-alive-store /var/cache/berry-alive-store /run/berry-alive-update /run/berry-alive-first /var/lib/berry-alive-update $CODE /etc/berry-alive-pins $RULES $CLOCK $KIOSK $OPENS
  [ ! -L /usr/local/bin/berry-pin ] || rm -f /usr/local/bin/berry-pin
  systemctl daemon-reload
  echo "Berry Alive is removed. Apps you added with its store are still there."
  [ ! -d /var/lib/private/berry-alive ] || echo "Its recordings are still in /var/lib/private/berry-alive. Delete that folder if you don't want them."
  exit 0
fi

case $PORT in ''|*[!0-9]*) fail "The port must be a number." ;; esac
[ "$PORT" -ge 1024 ] && [ "$PORT" -le 65535 ] || fail "Choose a port from 1024 to 65535."
python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null || fail "Berry Alive needs Python 3.9 or newer."
[ -z "$ALLOW" ] || python3 -c 'import ipaddress, sys; ipaddress.ip_network(sys.argv[1])' "$ALLOW" 2>/dev/null || fail "$ALLOW is not a network. Example: 100.64.0.0/10"

# While a card is being made, this runs inside the system on that card. Nothing can start there, so it is only put in place.
OFFLINE=; ! systemd-detect-virt --quiet --chroot 2>/dev/null || OFFLINE=1

OWNER=${SUDO_USER:-}
if [ -n "$TERMINAL$SCREEN" ]; then
  [ -z "$LOOK" ] || fail "--look-only cannot be combined with --terminal, --screen or --store."
  [ -n "$OWNER" ] && [ "$OWNER" != root ] || fail "For --terminal, --screen and --store, run this with sudo from your own account. Programs start as that account."
fi

cd "$(dirname "$0")"
[ -z "$UPDATES" ] || [ -z "$LOOK" ] || fail "--look-only cannot be combined with --updates."
[ -z "$UPDATES" ] || [ -s server/update-key.pub ] || fail "This copy of Berry Alive cannot check updates yet, so --updates is not possible."
[ -z "$UPDATES" ] || command -v ssh-keygen >/dev/null || fail "--updates needs ssh-keygen to check that an update is real: sudo apt install openssh-client"
[ -f server/berry_alive.py ] || fail "Run this from the Berry Alive folder."
[ "$(pwd -P)" != $APP ] || fail "Run this from your download, not from $APP."

systemctl stop berry-alive.service 2>/dev/null || true
[ -n "$OFFLINE" ] || python3 -c 'import socket, sys; s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(("", int(sys.argv[1])))' "$PORT" 2>/dev/null ||
  fail "Port $PORT is already in use. Choose another one with --port."

rm -rf $APP.new
mkdir -p $APP.new
cp -R server web examples store install install.sh README.md LICENSE $APP.new/
chown -R root:root $APP.new
chmod -R u=rwX,go=rX $APP.new
rm -rf $APP.old
[ ! -d $APP ] || mv $APP $APP.old
mv $APP.new $APP
rm -rf $APP.old
chmod 755 $APP/server/pins.py
[ -e /usr/local/bin/berry-pin ] && [ ! -L /usr/local/bin/berry-pin ] || ln -sfn $APP/server/pins.py /usr/local/bin/berry-pin

groups=
for g in video gpio systemd-journal; do getent group $g >/dev/null && groups="$groups $g"; done
sed -e "s|@GROUPS@|${groups# }|" -e "s|@ALLOW@|$ALLOW|" install/berry-alive.service > $UNITS/berry-alive.service
{
  echo "BERRY_PORT=$PORT"
  [ -z "$ALLOW" ] || echo "BERRY_ALLOW=$ALLOW"
  [ -z "$LOOK" ] || echo "BERRY_LOOK_ONLY=1"
  [ -z "$FOLDERS" ] || echo "BERRY_DU=/run/berry-alive-folders/sizes"
} > /etc/default/berry-alive

if [ -n "$FOLDERS" ]; then
  cp install/berry-alive-folders.service install/berry-alive-folders.timer $UNITS/
else
  systemctl disable --now berry-alive-folders.timer 2>/dev/null || true
  rm -f $UNITS/berry-alive-folders.service $UNITS/berry-alive-folders.timer
  rm -rf /run/berry-alive-folders
fi

systemctl daemon-reload
[ -z "$FOLDERS" ] || systemctl enable --now berry-alive-folders.timer
systemctl enable --quiet berry-alive.service
[ -n "$OFFLINE" ] || systemctl restart berry-alive.service

i=0
until [ -n "$OFFLINE" ] || python3 -c 'import sys, urllib.request; urllib.request.urlopen("http://127.0.0.1:%s/api/state" % sys.argv[1], timeout=2)' "$PORT" 2>/dev/null; do
  i=$((i + 1))
  [ $i -lt 15 ] || fail "It was installed but does not answer. To see why: journalctl -u berry-alive -n 30"
  sleep 1
done
[ -z "$OFFLINE" ] || echo "Put in place. It starts with the Pi."
[ -n "$OFFLINE" ] || {
echo "It's alive! On a phone or computer on the same network, open:"
echo "  http://$(hostname).local:$PORT"
for a in $(addresses); do echo "  http://$a:$PORT  (if the name does not work)"; done
echo "On the Pi's own screen, if it has one: http://localhost:$PORT"
}

if [ -n "$TERMINAL" ]; then
  if [ -n "$NEWCODE" ] || [ ! -s $CODE ]; then
    (umask 077; : > $CODE)
    SHOWN=$(python3 -B $APP/server/terminal.py --new-code $CODE)
    echo "Your terminal code is $SHOWN. Write it down: it is not shown again."
  else
    echo "The terminal keeps its code. For another one, add --new-code."
  fi
  chown "$OWNER" $CODE
  chmod 400 $CODE
  ARG=; [ $TERMINAL = screen ] || ARG=--network
  sed -e "s|@OWNER@|$OWNER|" -e "s|@ARG@|$ARG|" install/berry-alive-terminal.service > $UNITS/berry-alive-terminal.service
elif [ -e $UNITS/berry-alive-terminal.service ]; then
  echo "The terminal is now off."
  systemctl disable --quiet berry-alive-terminal.service 2>/dev/null || true
  rm -f $UNITS/berry-alive-terminal.service $CODE
fi

if [ -n "$SCREEN" ]; then
  sed -e "s|@OWNER@|$OWNER|" -e "s|@UID@|$(id -u "$OWNER")|" install/berry-alive-screen.service > $UNITS/berry-alive-screen.service
  if [ -d /etc/polkit-1/rules.d ]; then
    sed -e "s|@OWNER@|$OWNER|" install/berry-alive.rules > $RULES
    chmod 644 $RULES
  fi
  [ ! -d /etc/NetworkManager/dispatcher.d ] || install -o root -g root -m 755 install/berry-alive-time $CLOCK
  echo "On the Pi's own screen you can now also start apps, join Wi-Fi, pair a keyboard or mouse, open the terminal and turn the Pi off."
  command -v chromium >/dev/null || command -v chromium-browser >/dev/null || command -v firefox >/dev/null ||
    echo "This Pi has no web browser yet, and Berry Alive needs one on its own screen. To get it: sudo apt install chromium"
elif [ -e $UNITS/berry-alive-screen.service ]; then
  echo "Starting things on the Pi's own screen is now off. To keep it, add --screen."
  systemctl disable --quiet berry-alive-screen.service 2>/dev/null || true
  rm -f $UNITS/berry-alive-screen.service $RULES $CLOCK
fi

if [ -n "$STORE" ]; then
  command -v apt-get >/dev/null || fail "The app store needs apt, which this system does not have. Everything else is installed."
  cp install/berry-alive-store.service $UNITS/
  [ -z "$NEWPIN" ] || python3 -B $APP/server/store.py --forget-pin
  echo "The app store is on. On the Pi's own screen: Get new apps."
elif [ -e $UNITS/berry-alive-store.service ]; then
  echo "The app store is now off. To keep it, add --store. Apps you added stay."
  systemctl disable --quiet berry-alive-store.service 2>/dev/null || true
  rm -f $UNITS/berry-alive-store.service
fi

if [ -n "$UPDATES" ]; then
  cp install/berry-alive-update.service $UNITS/
  echo "Berry Alive tells you on the Pi's own screen when there is a new version."
elif [ -e $UNITS/berry-alive-update.service ]; then
  echo "Updates by tapping are now off. To keep them, add --updates."
  systemctl disable --quiet berry-alive-update.service 2>/dev/null || true
  rm -f $UNITS/berry-alive-update.service
fi

if [ -n "$CARD" ]; then
  # Whoever wants the plain desktop deletes $OPENS. An update does not bring it back.
  if [ ! -e $UNITS/berry-alive-first.service ] || [ -e $OPENS ]; then install -D -o root -g root -m 644 install/berry-alive-kiosk.desktop $OPENS; fi
  install -o root -g root -m 755 install/berry-alive-kiosk $KIOSK
  cp install/berry-alive-first.service $UNITS/
elif [ -e $UNITS/berry-alive-first.service ]; then
  systemctl disable --quiet berry-alive-first.service 2>/dev/null || true
  rm -f $UNITS/berry-alive-first.service $KIOSK $OPENS
fi

# What was chosen, so that an update can keep it: the account, then one option per line
{
  echo "$OWNER"
  [ "$PORT" = 3141 ] || printf '%s\n' --port "$PORT"
  [ -z "$ALLOW" ] || printf '%s\n' --allow "$ALLOW"
  [ -z "$FOLDERS" ] || echo --folders
  [ -z "$LOOK" ] || echo --look-only
  [ -z "$TERMINAL" ] || echo --terminal
  [ "$TERMINAL" != network ] || echo network
  [ -z "$SCREEN" ] || echo --screen
  [ -z "$STORE" ] || echo --store
  [ -z "$UPDATES" ] || echo --updates
  [ -z "$CARD" ] || echo --card
} > /etc/berry-alive-options
chmod 644 /etc/berry-alive-options

systemctl daemon-reload
[ -z "$TERMINAL" ] || systemctl enable --quiet berry-alive-terminal.service
[ -z "$SCREEN" ] || systemctl enable --quiet berry-alive-screen.service
[ -z "$STORE" ] || systemctl enable --quiet berry-alive-store.service
[ -z "$UPDATES" ] || systemctl enable --quiet berry-alive-update.service
[ -z "$CARD" ] || systemctl enable --quiet berry-alive-first.service
[ -z "$OFFLINE" ] || exit 0
# Last on purpose, and in one go: if you run this inside one of these terminals, it ends here. Without a unit file, this only stops them.
systemctl --no-block stop $([ -n "$TERMINAL" ] || echo berry-alive-terminal.service) $([ -n "$SCREEN" ] || echo berry-alive-screen.service) $([ -n "$STORE" ] || echo berry-alive-store.service) $([ -n "$UPDATES" ] || echo berry-alive-update.service) $([ -n "$CARD" ] || echo berry-alive-first.service) 2>/dev/null || true
[ -z "$TERMINAL$SCREEN$UPDATES" ] || systemctl --no-block restart ${TERMINAL:+berry-alive-terminal.service} ${SCREEN:+berry-alive-screen.service} ${STORE:+berry-alive-store.service} ${UPDATES:+berry-alive-update.service} ${CARD:+berry-alive-first.service}
