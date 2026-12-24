# Berry Alive

Your Raspberry Pi is alive. Now you can watch it.

![Berry Alive showing a Raspberry Pi 5](docs/berry-alive.gif)

*Recorded in demo mode, with made-up readings.*

Berry Alive draws the Pi it runs on, live, in your browser. Data moves along the board's traces as it is really moving. Processor cores heat up. The SD card fills like a gauge. The berry is made of your running programs: one bead each, bigger when a program uses more memory, brighter when it works harder.

**Nothing moves unless a reading is behind it.** If a dot travels from the USB port to the processor, that is USB traffic.

## Install

You need a Raspberry Pi with Raspberry Pi OS or another Linux that uses systemd, and Python 3.9 or newer. There is nothing else to download.

```sh
git clone https://github.com/OWNER/berry-alive.git
cd berry-alive
sudo ./install.sh
```

Then open `http://YOUR-PI.local:3141` on any device on the same network. (3141, like the number.)

| Option | What it does |
| --- | --- |
| `--port 8000` | Uses another port |
| `--folders` | Also measures private folders, so you can see what is filling the disk |
| `--allow 100.64.0.0/10` | Also answers another network, such as a VPN |
| `--uninstall` | Removes it |

To update, run `git pull` and then `sudo ./install.sh` again with the same options.

## Things to try

- **Tap anything.** Every part opens, and most readings tell you where they come from when you tap them.
- **Tap the berry**, then a bead, to see that program and its processes.
- **Drag the timeline** at the bottom to rewind the whole picture. It keeps ten-second readings for two days and five-minute readings for a month.
- **Plug something in.** It appears with its own cable.
- **Press Tour** for a walk around the board that starts with whatever needs attention.
- **Give it a screen.** On a display attached to the Pi, run `chromium --kiosk 'http://localhost:3141/?kiosk'`. The tour then starts by itself when nobody is touching it.

## What each model can show

The picture follows what your Pi can measure. Missing sensors are left out, never made up.

| | Pi 5, 500, CM5 | Pi 4, 400, CM4 | Pi 2, 3 | Zero family |
| --- | --- | --- | --- | --- |
| Processor, memory, storage, network, USB | ✓ | ✓ | ✓ | ✓ |
| Low-voltage and overheating warnings | ✓ | ✓ | ✓ | ✓ |
| GPIO pins (needs `pinctrl`) | ✓ | ✓ | ✓ | ✓ |
| Power use in watts, supply voltage | ✓ | | | |
| Fan, NVMe drives | if fitted | | | |

So far it has only been tested on a real **Raspberry Pi 5**. The other drawings have been checked with made-up readings. If you run it on another model, please open an issue and say how it went. A 400, 500 or compute module is drawn as its closest relative.

## Privacy and safety

- It has no accounts, no tracking and no cloud. The service is blocked from reaching the internet.
- It only answers private network addresses. **Anyone on your network can open the page**, and there is no password. They can see program names, connected devices, the Wi-Fi network's name and which ports are open. Don't install it on a network you don't trust.
- It never shows the arguments of a command, the contents of a file or people's account names.
- It can only look. There is no button that changes anything, and the server only answers read requests.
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
| `server/demo.py` | Made-up readings |
| `web/scene.js` | The picture. Board layouts are at the top, in millimetres |
| `web/pages.js` | The details panel, one function per page |
| `web/main.js` | Moving around, the timeline, the tour |

Good first contributions: try it on another model, correct a board layout, or give a kind of USB device its own drawing. Please keep the one rule: nothing moves without a reading behind it.

## License

The code is under the [MIT license](LICENSE). The fonts, Saira Condensed and B612, are under the [SIL Open Font License](web/fonts/OFL.txt).

Raspberry Pi is a trademark of Raspberry Pi Ltd. Berry Alive is an independent project and is not made or endorsed by Raspberry Pi Ltd.
