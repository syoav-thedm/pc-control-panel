# PC Control Panel

Turn an Android tablet (or any phone/tablet with a browser) into a gaming **desk companion and remote control for your Windows PC**. Clock, weather, live GPU/CPU/FPS stats, Spotify controls, a game launcher, a Stream Deck–style button grid, a live view of your screen, a touchpad and keyboard, file sharing, and a play-time tracker. All of it runs over your home Wi-Fi.

![Home](docs/home.jpg)

## Features

| Tab | What it does |
|---|---|
| **Home** | Big clock, weather for your city, GPU load + temp, CPU load, live game FPS, RAM, Spotify song with play/pause/skip/volume |
| **Apps** | Every shortcut on your Desktop with its real icon. Tap to launch, pin favourites, hide the rest |
| **Deck** | Your own hotkey buttons: Discord mute/deafen, Game Bar, OBS, any key combo, links, apps, typed text |
| **Live** | Watch your PC screen live on the tablet. Tap = click, double-tap = double-click, hold = right-click |
| **Touchpad** | Use the tablet as a touchpad (tap, 2-finger right-click, 2-finger scroll, drag) plus a keyboard (Hebrew and other languages work) |
| **Share** | Send text/links/photos/files to the PC, open links on the PC, pull the PC's clipboard and files to the tablet |
| **Play** | How long you played each game today and this week, with an optional break reminder |
| **Controls** | Lock / sleep / restart / shut down (with cancel), PC screenshot, per-app volume mixer |
| **Running** | See open windows, close them, or force-close a frozen game |

| | |
|---|---|
| ![Deck](docs/deck.jpg) | ![Live](docs/live.jpg) |
| ![Play](docs/play.jpg) | ![Controls](docs/ctrl.jpg) |
| ![Touchpad](docs/pad.jpg) | ![Share](docs/share.jpg) |
| ![Apps](docs/apps.jpg) | ![Running](docs/run.jpg) |

## Setup

1. Install **Python 3.10+** on your Windows PC from [python.org](https://www.python.org/downloads/) and tick *Add python.exe to PATH*.
2. Download this repo (green **Code** button → *Download ZIP*) and unzip it.
3. Double-click **`server.py`**. The first run installs three small packages (`psutil`, `pycaw`, `comtypes`), then shows something like:
   ```
   PC CONTROL PANEL v4 is running
   On your tablet, open:  http://192.168.1.23:8765
   ```
4. On your tablet (same Wi-Fi), open that address in Chrome, then use **⋮ → Add to Home screen** so it opens like an app.
5. Allow Python through Windows Firewall (Private networks) if asked.

If double-clicking opens an editor instead, open a terminal in the folder and run `py server.py`.

### Optional extras
- **FPS counter:** run [MSI Afterburner](https://www.msi.com/Landing/afterburner) (it includes RivaTuner, which provides the FPS number).
- **GPU stats on AMD/Intel and CPU temperature:** run [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor) with *Options → Remote Web Server → Run*. NVIDIA GPUs work out of the box.
- **Weather:** tap the weather line on the Home tab and search for your city (uses [Open-Meteo](https://open-meteo.com), no API key).

## Good to know
- Works with **Windows Smart App Control** on: it only uses Python's built-in modules plus pure-Python packages.
- Your settings (pinned apps, deck buttons, weather city) live in `config.json`, and play time in `playtime.json`. Both stay on your PC and are not uploaded anywhere.
- Files you send land in **Desktop\Desk Companion Share**, and PC screenshots in **Pictures\Desk Companion**.
- The touchpad, keyboard and Live clicks can't control apps running as Administrator, and some anti-cheat games ignore simulated input.
- Fullscreen-exclusive games may show black in Live view and screenshots.

## Security
There is no password. **Anyone on your Wi-Fi who knows the address can control your PC**, including typing, clicking, shutting it down and reading the clipboard. Only run it on a home network you trust, and close the window when you're not using it.

## How it works
`server.py` is a single-file Python web server (standard library + ctypes for Win32/GDI+/SendInput, `pycaw` for the volume mixer). `dashboard.html` is the whole tablet app: plain HTML/CSS/JS with no build step. The touchpad uses a small built-in WebSocket for low latency, and the Live view is an MJPEG stream encoded with Windows' GDI+.

## License
MIT. See [LICENSE](LICENSE).
