# Berry Alive

A live, animated picture of the one Raspberry Pi it runs on. `README.md` says what it does, how to run it and what each file holds.

## Rules
- Nothing on the page moves without a real reading behind it. A missing sensor is left out, never made up.
- Only this Pi. No views of other machines.
- Standard library Python on the server and plain JavaScript on the page. No dependencies, no build step, no outside downloads.
- Looking is always safe: GET requests change nothing. The few things a visitor can start are POST requests that only the page itself can send (`do_POST`), change no settings (the terminal aside), stop by themselves, and are left out with `--look-only`.
- Anything that could change the Pi or what is wired to it needs the owner to switch it on at the Pi first. Being on the same network is not enough. Pins work this way: only those named with `berry-pin` can be switched. The terminal too: off by default, turned on with `install.sh --terminal`, behind a code. Apps, the real terminal app and Bluetooth on the Pi's own screen: off by default, turned on with `install.sh --screen`.
- The app store (`server/store.py`, off by default, `install.sh --store`) runs as root, so keep it small. Its list is `store/apps.json`. A copy on the website may add apps, and nothing else: never let it change or remove what came with Berry Alive. It takes an app's id and a PIN, never a package name or command. An app joins the list only after it was installed, opened and removed on a real Pi, and only from the Pi's own software library.
- Updates (`server/update.py`, `install.sh --updates`) run as root and always ask first. Nothing from the website is used before its signature is checked against `server/update-key.pub`. The private key never goes into this repository, onto a website or onto a Pi. Test with a throwaway key, and put a version that does not start through it as well.
- Downloads are untrusted. Looking at one only reads it, and it runs only from its own page, for the exact file that was shown. File names and programs stay on the Pi's own screen: another device only gets the web pages.
- The first screen is for people who have never seen a Raspberry Pi: few big buttons, plain words, nothing that can go wrong by accident. Tools for experts stay one step behind it, under Look inside.
- A Wi-Fi password goes only to NetworkManager, through its input. Never in a command, the shared state, the recordings or the logs.
- What is typed or shown in the terminal never goes into the shared live state, the recordings or the logs.
- Never send command arguments, file contents or account names to the page.
- This repository is public. Put nothing personal in it: no names, addresses, host names or email.

## Checks
- `python3 -m unittest discover tests`
- Look at the page in every model: `python3 server/berry_alive.py --demo pi5` (also `pi4`, `pi3`, `zero`), wide and phone-sized.
- Say plainly which models were tested on real hardware. So far that is the Pi 5 and the Pi 4.
