# PC Control Panel

Turn an Android tablet (or any phone/tablet with a browser) into a gaming **desk companion and remote control for your Windows PC**. Clock, weather, live GPU/CPU/FPS stats, Spotify controls, a game + Steam launcher, a Stream Deck–style button grid with macros, a Discord voice panel, a live view of your screen, a touchpad and keyboard, file sharing, timers and alarms, network/ping stats, and a play-time tracker. All of it runs over your home Wi-Fi, or from anywhere through Tailscale, with an optional PIN.

![Home](docs/home.jpg)

## Features

| Tab | What it does |
|---|---|
| **Home** | Big clock, weather for your city, GPU load + temp, CPU load, live game FPS, RAM, Spotify song with play/pause/skip/volume |
| **Apps** | Every shortcut on your Desktop with its real icon, plus your whole **Steam library** with cover art. Tap to launch |
| **Deck** | Your own hotkey buttons: Discord mute/deafen, Game Bar, OBS, any key combo, links, apps, Steam games, typed text, and **macros** that run several steps in a row |
| **Voice** | Discord voice panel: who's in your channel, who's talking, mute/deafen yourself, per-person volume and mute |
| **Live** | Watch your PC screen live on the tablet. Tap = click, double-tap = double-click, hold = right-click |
| **Touchpad** | Use the tablet as a touchpad (tap, 2-finger right-click, 2-finger scroll, drag) plus a keyboard (Hebrew and other languages work) |
| **Share** | Send text/links/photos/files to the PC, open links on the PC, pull the PC's clipboard and files to the tablet |
| **Play** | How long you played each game today and this week, with an optional break reminder |
| **Timer** | Countdown timers, a stopwatch, and alarms. They can also pop up on the PC |
| **Controls** | Lock / sleep / restart / shut down (with cancel), PC screenshot, per-app volume mixer |
| **System** | Live download/upload speed, ping to game services (editable), and open windows you can close or force-close |
| **⚙ Settings** | Themes, 12/24h clock, PIN lock, start with Windows, Discord setup, stop the server |

| | |
|---|---|
| ![Deck](docs/deck.jpg) | ![Voice](docs/voice.jpg) |
| ![Timer](docs/timer.jpg) | ![System](docs/run.jpg) |
| ![Live](docs/live.jpg) | ![Play](docs/play.jpg) |
| ![Controls](docs/ctrl.jpg) | ![Settings](docs/settings.jpg) |
| ![Touchpad](docs/pad.jpg) | ![Share](docs/share.jpg) |

## Setup

1. Install **Python 3.10+** on your Windows PC from [python.org](https://www.python.org/downloads/) and tick *Add python.exe to PATH*.
2. Download this repo (green **Code** button → *Download ZIP*) and unzip it.
3. Double-click **`server.py`**. The first run installs three small packages (`psutil`, `pycaw`, `comtypes`), then shows something like:
   ```
   PC CONTROL PANEL v5 is running
   On your tablet, open:  http://192.168.1.23:8765
   ```
4. On your tablet (same Wi-Fi), open that address in Chrome, then use **⋮ → Add to Home screen** so it opens like an app.
5. Allow Python through Windows Firewall (Private networks) if asked.
6. Open **⚙ Settings** on the tablet and **set a PIN**. You can also turn on *Start with Windows* there, so it runs hidden in the background from then on.

If double-clicking opens an editor instead, open a terminal in the folder and run `py server.py`.

### Use it away from home (Tailscale)
1. Install [Tailscale](https://tailscale.com/download) (free) on the PC and sign in.
2. Install the Tailscale app on your phone/tablet and sign in to the **same account**.
3. Restart `server.py`. It prints an *Away from home* address like `http://my-pc.tailxxxx.ts.net:8765`, which also shows in ⚙ Settings.
4. Open that address on your phone or tablet, wherever you are, with Tailscale switched on.

Nothing is exposed to the public internet: only devices signed in to your Tailscale account can reach the PC. As an extra safeguard, **away-from-home access is refused until a PIN is set**, and the Live view defaults to a *Data saver* mode for mobile data. The PC has to be on and awake. If Windows Firewall blocks it, allow Python on *Public* networks too, because Windows often treats the Tailscale connection as public.

### Optional extras
- **FPS counter:** run [MSI Afterburner](https://www.msi.com/Landing/afterburner) (it includes RivaTuner, which provides the FPS number).
- **GPU stats on AMD/Intel and CPU temperature:** run [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor) with *Options → Remote Web Server → Run*. NVIDIA GPUs work out of the box.
- **Weather:** tap the weather line on the Home tab and search for your city (uses [Open-Meteo](https://open-meteo.com), no API key).
- **Discord voice panel:** create an app at [discord.com/developers/applications](https://discord.com/developers/applications), copy its *Client ID* and *Client Secret* from OAuth2, add the redirect `http://localhost`, and paste both into ⚙ Settings. Approve the popup in Discord once. Without this, the Voice tab's mute/deafen buttons send Discord's default hotkeys (Ctrl+Shift+M / Ctrl+Shift+D).

## Good to know
- Works with **Windows Smart App Control** on: it only uses Python's built-in modules plus pure-Python packages.
- Your settings (pinned apps, deck buttons, weather city, PIN hash, alarms, Discord login) live in `config.json`, and play time in `playtime.json`. Both stay on your PC and are not uploaded anywhere.
- Files you send land in **Desktop\Desk Companion Share**, and PC screenshots in **Pictures\Desk Companion**.
- The touchpad, keyboard and Live clicks can't control apps running as Administrator, and some anti-cheat games ignore simulated input.
- Fullscreen-exclusive games may show black in Live view and screenshots.

## Security
**Set a PIN** (⚙ Settings). Without one, anyone on your Wi-Fi who knows the address can control your PC, including typing, clicking, shutting it down and reading the clipboard. With a PIN, every device has to enter it once, and the device then stays logged in. Wrong guesses are rate-limited and the PIN is stored only as a salted hash. Traffic is plain HTTP on your local network, so only use it on a home network you trust.

## How it works
`server.py` is a single-file Python web server (standard library + ctypes for Win32/GDI+/SendInput, `pycaw` for the volume mixer). `dashboard.html` is the whole tablet app: plain HTML/CSS/JS with no build step. The touchpad uses a small built-in WebSocket for low latency, and the Live view is an MJPEG stream encoded with Windows' GDI+. The Discord panel talks to the Discord desktop app over its local RPC pipe, the Steam library is read from Steam's own `.acf` files, and *Start with Windows* adds a `pythonw` entry under `HKCU\…\Run`.

## License
MIT. See [LICENSE](LICENSE).
