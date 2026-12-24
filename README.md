# Berry Alive

Your Raspberry Pi is alive. Now you can watch it.

![Berry Alive showing a Raspberry Pi 5](docs/berry-alive.gif)

*Recorded in demo mode, with made-up readings.*

Berry Alive draws the Pi it runs on, live, in your browser. Data moves along the board's traces as it is really moving. Processor cores heat up. The SD card fills like a gauge. The berry is made of your running programs: one bead each, bigger when a program uses more memory, brighter when it works harder.

**Nothing moves unless a reading is behind it.** If a dot travels from the USB port to the processor, that is USB traffic.

## Where it stands

**Version 0.3.0 is an early test version.** Expect rough edges, and please [tell us what goes wrong](https://github.com/simbimbo/berry-alive/issues).

| | |
| --- | --- |
| Tried on a real Pi | On a Pi 5: the picture, the check-up and every app in the store. On a Pi 4: the home screen, the welcome, joining Wi-Fi, restarting, and one-tap updates with a test key |
| Only tried with made-up readings | The drawings for all other models |
| Not tried yet | The ready-made card for everyone: no Pi has been started from it, and its country step and first password have never run on a real card. An earlier, private card did start on a Pi 4. Also: turning the Pi off from the screen, pairing a real keyboard or mouse, switching a real pin |

## Start at home

The first screen is for everyone. The berry says how the Pi is doing, and next to it are a few big buttons. On the Pi's own screen, with `--screen`, a short welcome says hello, helps you get online and suggests a first app. From there you can open apps, join a **Wi-Fi** network by touch, add a wireless keyboard or mouse, and **turn the Pi off** safely.

**Look inside** opens the live picture, with the timeline, the check-up and, if you turned it on, the terminal. **Home** brings you back. A phone or computer remembers which of the two you like. The Pi's own screen always starts at home, unless you add `?inside` to the address.

## Give it a check-up

Is it the power supply, the heat, the card or the Wi-Fi? Press **Check-up** and the Pi finds out. For about a minute it really works: it writes and reads a test file, sends messages to the router and runs every core at full effort, while you watch it happen on the board. Then it tells you in plain words what to fix.

Change something, such as the case, the card or the power supply, and check again. It shows what got better.

## Switch real things

Wire a relay board or an LED to the Pi, give the pin a name, and it becomes a big switch on the touchscreen and the web page:

```sh
sudo berry-pin 17 "Desk lamp"            # a switch on the Pi's own screen
sudo berry-pin 17 "Desk lamp" --network  # and from your phone
sudo berry-pin 22 "Doorbell" --press     # a push button: on for half a second
sudo berry-pin 17 --remove
```

17 is the GPIO number. Tap the header on the picture to find it. If your relay board works the other way round, add `--reverse`. The switch shows what the pin really does: it is read back after every tap.

**Mind the wiring.** A pin can drive a small LED through a resistor, and nothing bigger. Use a relay or driver board for everything else, and never connect a pin to mains power. A switch stays as it is if Berry Alive stops. What happens at a restart depends on the pin and your board, so don't use this for anything that could be dangerous when it is on, off or stuck.

## Start apps and downloads

Downloaded something and not sure how to start it? Tap **Apps** on the Pi's own screen.

- **Your downloads** says what each file is in plain words: a Python program, a packed folder, an app to install, or something made for Windows that will never run on a Pi. Tap one to see what it needs and what it uses before you run it.
- **Apps** has everything in the Pi's menu as big tiles. A bar at the bottom always brings you back, or closes what you opened.
- **Web pages on this Pi** finds the pages that other programs here serve. These also open from your phone.
- When something stops, you get a reason you can use, such as "It needs a part called pygame that is not on this Pi yet", and a button to add it if Raspberry Pi OS has it.

Looking at a download only reads it. Nothing in it runs until you press Run on its own page, and if the file changes in between, you are asked to look again. Berry Alive cannot tell whether a program is safe, so only run what you trust. Programs start as you, with the same rights as if you had started them yourself.

This is **off** until you turn it on at the Pi:

```sh
sudo ./install.sh --screen
```

It needs a Pi with a screen and a desktop. There is no code: anyone who can touch the screen can start programs as you. Other devices can only open the web pages. An example game, Berry pop, is included.

## Add apps from the store

New to the Pi and want something to do with it? Tap **Get new apps** on the Pi's own screen. Pick one, see how big it is, and press Install. When it is ready there is an Open button, and later Update and Remove.

It is **off** until you turn it on at the Pi. This also turns on `--screen`:

```sh
sudo ./install.sh --store
```

- The list is short on purpose: 16 free apps, from Scratch and Tux Paint to LibreOffice and Kodi. The store can add nothing else. The list is one file, [`store/apps.json`](store/apps.json), and it comes with Berry Alive.
- Once a day, when someone looks at the store, it asks `appalogue.com` if there is a newer list, so new apps show up without an update. We host only the list, never the apps. A list from there can only add names from the library your Pi already uses. It cannot change the apps that came with Berry Alive, or remove software that was there before. Without an answer, the store works with the list it has.
- Everything comes from the software library your Pi already uses (`apt`), so the apps get the same security updates.
- The first time, you choose a PIN of four digits. It is needed to add, update or remove something. After five wrong tries it waits. Forgot it? `sudo ./install.sh --store --new-pin`, plus any other options you use.
- It never removes other software to make an app fit, stops before the memory card gets full, and takes away only what it added itself. What you made with an app stays.
- Other devices cannot use it.

## Update with one tap

With `sudo ./install.sh --updates` (plus the other options you use), the Pi's own screen says when there is a new version and what is new in it. Nothing happens until you tap **Update now**. Your apps and settings stay, and if the new version does not start, the old one comes back by itself.

Once a day it asks `appalogue.com` if there is something new. It only accepts a version that is signed with Berry Alive's own key and is newer than yours, so a website that was broken into cannot put anything else on your Pi. Other devices on your network cannot start an update.

*New: 0.3.0 is the first version published this way, so there is nothing newer to find yet.*

## Use the terminal

A real terminal on the touchscreen or in the browser, made for people who don't live in one. Tap a ready-made command such as **Free space** or **Busiest programs**, and see the real command behind it. Commands that change something are typed for you, and nothing runs until you press Enter. It has its own on-screen keyboard, and keys for Esc, Tab, Ctrl and Stop.

It is **off** until you turn it on at the Pi:

```sh
sudo ./install.sh --terminal            # on the Pi's own screen
sudo ./install.sh --terminal network    # also from other devices
```

With `--screen`, the Terminal button on the Pi's own screen opens the Pi's real terminal app instead, with a keyboard for fingers under it and an X to close it. It asks for no code. The same option lets you pair a Bluetooth keyboard or mouse by touch.

The installer shows a code once. Whoever has that code can do everything your account can, `sudo` included. It locks after ten minutes without typing. Your shell keeps running, and the code brings it back.

## Install

You need a Raspberry Pi with Raspberry Pi OS or another Linux that uses systemd, and Python 3.9 or newer. There is nothing else to download.

```sh
git clone https://github.com/simbimbo/berry-alive.git
cd berry-alive
sudo ./install.sh
```

When it is done, the installer shows the address to open. (The port is 3141, like the number.)

### No screen on the Pi?

You don't need one. Berry Alive is a web page, so any phone, tablet or computer on the same network can show it.

1. **Get to the Pi.** If you haven't yet, turn on SSH and set the Wi-Fi in Raspberry Pi Imager when you write the card. Then, on your computer, run `ssh YOU@YOUR-PI.local` and install Berry Alive as above.
2. **Open the page.** On your phone or computer, go to `http://YOUR-PI.local:3141`, with the Pi's own name in place of `YOUR-PI`. Type the `http://` too.
3. **If the name doesn't work,** use the Pi's number instead, such as `http://192.168.1.20:3141`. The installer shows it, `hostname -I` on the Pi does too, and so does your router's list of devices. Your router may give the Pi a new number one day, so try the name first.

Still nothing? Check that both devices are on the same network, and not on a guest Wi-Fi, which often keeps devices apart. If you turned on a firewall on the Pi, let your own network in. With `ufw` that is `sudo ufw allow from 192.168.1.0/24 to any port 3141 proto tcp`, with your network's numbers. Don't open the port on your router: the page is not made for the internet.

Two things are only on the Pi's own screen unless you say otherwise. For the terminal, install with `--terminal network`. For a switch, add `--network` to `berry-pin`. Read [Privacy and safety](#privacy-and-safety) first.

| Option | What it does |
| --- | --- |
| `--port 8000` | Uses another port |
| `--folders` | Also measures private folders, so you can see what is filling the disk |
| `--allow 100.64.0.0/10` | Also answers another network, such as a VPN |
| `--screen` | On the Pi's own screen: start apps and downloads, join Wi-Fi, pair a Bluetooth keyboard or mouse, open the real terminal app, and turn the Pi off. No code |
| `--store` | The same, and an app store with a fixed list, behind a PIN |
| `--updates` | Says on the Pi's own screen when there is a new version, and installs it with one tap |
| `--new-pin` | With `--store`: forgets the PIN, so a new one can be chosen |
| `--terminal` | Turns on the terminal, on the Pi's own screen. Add `network` for other devices too |
| `--new-code` | With `--terminal`: replaces the code |
| `--look-only` | Leaves out the check-up, the terminal, the switches and Apps, so visitors can start nothing |
| `--uninstall` | Removes it |

To update, run `git pull` and then `sudo ./install.sh` again with the same options.

## A ready-made card

`sudo tools/make-card.sh FOLDER` makes one image file with Raspberry Pi OS and Berry Alive on it, to put on a memory card. It is an early test version: no real Pi has been started from it yet.

A card like that knows nothing about its owner. The welcome asks for the country, which sets the Wi-Fi rules, the keyboard and the time, then for the Wi-Fi. Tux Paint and Frozen Bubble are already there, so the first tap opens something. A password can be set later, under How is my Pi?. Until there is one, nobody can sign in from another device and `sudo` does not work. The app store and updates work without it. The first password can be chosen by whoever is at the Pi's own screen, once. It goes straight to the system, and is never part of a command, the recordings or the logs. Berry Alive runs nothing you downloaded until there is a password, because a program could otherwise choose it and take over the Pi. It cannot stop a program that you start in another way before that, such as from the desktop's own file manager.

## Things to try

- **Tap anything.** Every part opens, and most readings tell you where they come from when you tap them.
- **Tap the berry**, then a bead, to see that program and its processes.
- **Drag the timeline** at the bottom to rewind the whole picture. It keeps ten-second readings for two days and five-minute readings for a month.
- **Tap the clock** to choose AM and PM, 24 hours or UTC. On the Pi's own screen you can also tell the Pi where it is.
- **Plug something in.** It appears with its own cable.
- **Give it a screen.** On a display attached to the Pi, run `chromium --kiosk 'http://localhost:3141/?kiosk'`. No Chromium on your Pi? `sudo apt install chromium`.

## What each model can show

The picture follows what your Pi can measure. Missing sensors are left out, never made up.

| | Pi 5, 500, CM5 | Pi 4, 400, CM4 | Pi 2, 3 | Zero family |
| --- | --- | --- | --- | --- |
| Processor, memory, storage, network, USB | ✓ | ✓ | ✓ | ✓ |
| Low-voltage and overheating warnings | ✓ | ✓ | ✓ | ✓ |
| GPIO pins (needs `pinctrl`) | ✓ | ✓ | ✓ | ✓ |
| Power use in watts, supply voltage | ✓ | | | |
| Fan, NVMe drives | if fitted | | | |

So far it has been tested on a real **Raspberry Pi 5** and **Raspberry Pi 4**. The other drawings have been checked with made-up readings. Live pins and the installer's `--terminal` option are new and have only been tried in demo mode or a preview. If you run it on another model, please open an issue and say how it went. A 400, 500 or compute module is drawn as its closest relative.

## Privacy and safety

- It has no accounts, no tracking and no cloud. The service that shows the page is blocked from reaching the internet. The app store, if you turn it on, downloads apps and asks for a newer list as described above. Nothing about you or your Pi is sent along.
- It only answers private network addresses. **Anyone on your network can open the page**, and there is no password. They can see program names, connected devices, the Wi-Fi network's name and which ports are open. Don't install it on a network you don't trust.
- It never shows the arguments of a command, the contents of a file or people's account names.
- The check-up is the only thing a visitor can start without a code, and anyone on your network can start it. It changes no settings. It writes one 64 MB test file and deletes it, runs one at a time, rests in between, and stops early if the processor reaches 82 °C. Other programs go first while it runs. `--look-only` leaves it out.
- Only pins you have named at the Pi can be switched. With `--network`, anyone on your network can switch them, without a code. The names are visible on the page. A pin that a driver or another program holds is left alone, as far as the system can tell.
- The terminal is off unless you turn it on. It is a separate program that runs as you and checks the code itself. Five wrong codes make it pause, and each one after that makes it pause longer. **The page is not encrypted**, so with `--terminal network` someone who can listen in on your network could read the code and what you type. Only use that on a network you trust, and never open it to the internet. Opening it, or trying a wrong code, shows up in the list of what happened.
- `--screen` also lets your account join Wi-Fi networks, choose the time zone and turn the Pi off without a password, through one small rule in `/etc/polkit-1/rules.d`. A Wi-Fi password goes straight to the Pi's own network settings. It is never part of a command, a recording or a log.
- With `--screen`, a small script for NetworkManager makes the Pi fetch the time again as soon as it has a network.
- Other web pages cannot start anything behind your back. The server only accepts these requests from its own page.
- It runs as a throwaway system account that can write only to its own recordings.
- `--folders` adds a second small service that can read folder sizes everywhere but has no network access. With it, folder names inside home folders become visible on the page. Folders for keys and passwords stay hidden.

## Working on it

There is no build step and there are no dependencies. The server is one Python file, and the page is plain JavaScript on a canvas.

```sh
python3 server/berry_alive.py --demo pi5     # also: pi4, pi3, zero
python3 -m unittest discover tests
```

Demo mode shows made-up readings, so you can work on the page without a Pi. The page says "Demo" while it is on.

| File | What is in it |
| --- | --- |
| `server/berry_alive.py` | Reads the Pi, records, serves |
| `server/checkup.py` | The check-up and its verdicts |
| `server/workout.py` | The hard work one core does during a check-up |
| `server/pins.py` | Live pins, and the `berry-pin` command |
| `server/launch.py`, `server/windows.py` | Finds and explains what can be started, and places its windows |
| `server/store.py`, `store/apps.json` | The app store: the PIN and installing, and the list of apps |
| `server/update.py`, `tools/make-update.sh` | One-tap updates, and making one |
| `server/everyday.py` | Joining Wi-Fi, the time zone, and turning the Pi off |
| `examples/` | Small programs to start and to change |
| `server/desktop.py`, `server/bluetooth.py` | For hands on the Pi's own screen: the real terminal app, and pairing a keyboard or mouse |
| `server/terminal.py` | The terminal: the code and the shell |
| `server/demo.py` | Made-up readings |
| `web/scene.js` | The picture. Board layouts are at the top, in millimetres |
| `web/term.js`, `web/vt.js` | The terminal window, and the screen inside it |
| `web/home.js` | The home screen, the welcome, Wi-Fi and turning off |
| `web/pages.js` | The details panel, one function per page |
| `web/main.js` | Moving around, the timeline |

Good first contributions: try it on another model, correct a board layout, or give a kind of USB device its own drawing. Please keep the one rule: nothing moves without a reading behind it.

## License

The code is under the [MIT license](LICENSE). The fonts, Saira Condensed and B612, are under the [SIL Open Font License](web/fonts/OFL.txt).

Raspberry Pi is a trademark of Raspberry Pi Ltd. Berry Alive is an independent project and is not made or endorsed by Raspberry Pi Ltd.
