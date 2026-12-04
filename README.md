# PC Control Panel

Turn an Android tablet (or any phone/tablet with a browser) into a gaming **desk companion and remote control for your Windows PC**. Clock, weather, live GPU/CPU/FPS stats, Spotify controls, a game + Steam launcher, a Stream Deck–style button grid with macros, a soundboard, a Fortnite item shop, a local AI chat, a Discord voice panel, game news and Fortnite stats, a window and process manager, a file browser, a webcam view, a live view of your screen, a touchpad and keyboard, file sharing, notes and to-dos, free-game alerts, timers and alarms, game mode, screen brightness, stats history, network/ping stats, and a play-time tracker. All of it runs over your home Wi-Fi.

![Home](docs/home.jpg)

## Features

| Tab | What it does |
|---|---|
| **Home** | Clock, weather for your city, GPU load + temp, CPU load, live game FPS, RAM, Spotify controls, **live chips** (play time, ping, next timer/alarm, Discord channel, mic), **quick actions** (mic mute, game mode, screenshot, lock, switch sound output, speed test), a **Right now** card (latest game news, today's Fortnite shop pick, free Epic game) and shortcuts to every tab |
| **Apps** | Every shortcut on your Desktop with its real icon, your whole **Steam library** with cover art, a **🎲 Pick a game** wheel for when you can't decide, and **website shortcuts** (with site icons) that open on the PC |
| **Windows** | Every open window: bring to front, minimize, maximize, close, or **move it to another monitor**. Switch to **Processes** to see what uses the most CPU and RAM and end it |
| **Files** | Browse your PC's drives and folders, see sizes and dates, preview photos/videos/PDFs, open a file on the PC or **download it to the tablet** |
| **Deck** | Your own hotkey buttons: Discord mute/deafen, Game Bar, OBS, any key combo, links, apps, Steam games, typed text, and **macros** that run several steps in a row |
| **Sounds** | Soundboard: tap to play sounds on the PC speakers. Comes with 6 starter sounds; add your own MP3/WAV from the tablet, set each one's volume |
| **Voice** | Discord voice panel: who's in your channel, who's talking, mute/deafen yourself, per-person volume and mute |
| **Live** | Watch your PC screen live on the tablet. Tap = click, double-tap = double-click, hold = right-click |
| **Cam** | Live view of the PC's webcam with a snapshot button. The camera is only on while the tab is open |
| **Touchpad** | Use the tablet as a touchpad (tap, 2-finger right-click, 2-finger scroll, drag) plus a keyboard (Hebrew and other languages work) |
| **Share** | Send text/links/photos/files to the PC, open links on the PC, **clipboard history** (last 25 things copied on the PC, kept only in memory), and files from the PC |
| **AI** | Chat with a local AI running on your PC through [Ollama](https://ollama.com). Pick a model, answers stream in, code shows in blocks, stop anytime |
| **Notes** | Quick notes and a to-do list, saved on the PC so every device sees the same thing |
| **News** | **Server status** for Fortnite, Epic, Steam and Discord (a red chip shows on Home if one is down), latest Fortnite news, Minecraft Java patch notes and news, and Steam news for the games you played recently. Tap to open the full story on the PC |
| **Free games** | This week's free Epic games (and next week's), Steam/Epic/GOG giveaways, and top Steam deals, opened on the tablet or the PC |
| **Fortnite** | Today's Item Shop with prices, discounts, rarity and time left, plus filters and search, and **My stats**: wins, K/D, win rate, matches by mode and input, Battle Pass level (data from [fortnite-api.com](https://fortnite-api.com)) |
| **Play** | How long you played each game today and this week, with an optional break reminder |
| **Timer** | Countdown timers, a stopwatch, a **Focus (Pomodoro) timer** (25/5, 50/10, 15/3), and alarms. They can also pop up on the PC |
| **Calc** | Calculator plus a converter for currency (live rates, ₪ included), length, weight, temperature, speed, data, time and volume |
| **Vibe** | Fullscreen RGB music visualizer (bars, circle or wave) that bounces to whatever the PC is playing, with the song name |
| **Controls** | Lock / sleep / restart / shut down (with cancel), **game mode** (max performance power plan, closes the apps you pick, mutes notification sounds), **mic mute** button and **sound output switcher** (speakers / headphones / monitor), **screen brightness** per monitor, a warm-screen filter, **resolution and refresh rate** (changes back after 15 s unless you tap Keep), **wallpaper** from a tablet photo, PC screenshot, per-app volume mixer |
| **Tools** | **App updates** through winget (update one or all), **start with Windows** switches for every startup app, a **power timer** (shut down / restart / sleep / lock in X minutes or at a time), and a **keep PC awake** switch |
| **PC info** | CPU, GPU + driver, RAM, motherboard, disks, Windows version, uptime and IP; Wi-Fi name, signal, band and speed; **crash history** (blue screens with a plain-English explanation, GPU driver resets, sudden shutdowns, app crashes); and **every sensor and fan** |
| **System** | Stats history charts (GPU/CPU load and temp, FPS, RAM over the last hour), live download/upload speed, ping to game services (editable), and an **internet speed test** (ping, download, upload) with history |
| **⚙ Settings** | Themes, 12/24h clock, start with Windows, Discord setup, Fortnite stats setup, stop the server |

| | |
|---|---|
| ![Tools](docs/tools.jpg) | ![PC info](docs/pcinfo.jpg) |
| ![Vibe](docs/vibe.jpg) | ![Calc](docs/calc.jpg) |
| ![Windows](docs/windows.jpg) | ![Files](docs/files.jpg) |
| ![News](docs/news.jpg) | ![Fortnite stats](docs/fnstats.jpg) |
| ![Deck](docs/deck.jpg) | ![Sounds](docs/sounds.jpg) |
| ![Free games](docs/deals.jpg) | ![Notes](docs/notes.jpg) |
| ![Fortnite](docs/fortnite.jpg) | ![AI](docs/ai.jpg) |
| ![Voice](docs/voice.jpg) | ![Apps](docs/apps.jpg) |
| ![Timer](docs/timer.jpg) | ![System](docs/run.jpg) |
| ![Live](docs/live.jpg) | ![Play](docs/play.jpg) |
| ![Controls](docs/ctrl.jpg) | ![Settings](docs/settings.jpg) |
| ![Touchpad](docs/pad.jpg) | ![Share](docs/share.jpg) |

## Setup

1. Install **Python 3.10+** on your Windows PC from [python.org](https://www.python.org/downloads/) and tick *Add python.exe to PATH*.
2. Download this repo (green **Code** button → *Download ZIP*) and unzip it.
3. Double-click **`server.py`**. The first run installs three small packages (`psutil`, `pycaw`, `comtypes`), then shows something like:
   ```
   PC CONTROL PANEL v9 is running
   On your tablet, open:  http://192.168.1.23:8765
   ```
4. On your tablet (same Wi-Fi), open that address in Chrome, then use **⋮ → Add to Home screen** so it opens like an app.
5. Allow Python through Windows Firewall (Private networks) if asked.
6. Optional: in **⚙ Settings** on the tablet, turn on *Start with Windows* so it runs hidden in the background from then on.

If double-clicking opens an editor instead, open a terminal in the folder and run `py server.py`.

### Optional extras
- **FPS counter:** run [MSI Afterburner](https://www.msi.com/Landing/afterburner) (it includes RivaTuner, which provides the FPS number).
- **GPU stats on AMD/Intel, CPU temperature, and the full sensor list on PC info:** run [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor) with *Options → Remote Web Server → Run*. NVIDIA GPUs work out of the box.
- **AI chat:** install [Ollama](https://ollama.com) on the PC, then run `ollama pull llama3.2` in a terminal. A different Ollama address can be set from the AI tab's ⚙ button.
- **Fortnite stats:** get a free API key at [dashboard.fortnite-api.com](https://dashboard.fortnite-api.com) (sign in with Discord), then enter it with your Epic name in ⚙ Settings. Your stats must be public: in Fortnite, *Settings → Account and Privacy → Show on Career Leaderboard*.
- **Webcam:** the Cam tab has a *Set up camera* button that installs OpenCV (`opencv-python-headless`, about 40 MB) once. If you already have [ffmpeg](https://ffmpeg.org) on your PATH, it uses that instead.
- **Weather:** tap the weather line on the Home tab and search for your city (uses [Open-Meteo](https://open-meteo.com), no API key).
- **Discord voice panel:** create an app at [discord.com/developers/applications](https://discord.com/developers/applications), copy its *Client ID* and *Client Secret* from OAuth2, add the redirect `http://localhost`, and paste both into ⚙ Settings. Approve the popup in Discord once. Without this, the Voice tab's mute/deafen buttons send Discord's default hotkeys (Ctrl+Shift+M / Ctrl+Shift+D).

## Good to know
- Works with **Windows Smart App Control** on: it only uses Python's built-in modules plus pure-Python packages.
- Your settings (pinned apps, deck buttons, weather city, alarms, Discord login) live in `config.json`, play time in `playtime.json`, and notes in `notes.json`. Both stay on your PC and are not uploaded anywhere.
- Files you send land in **Desktop\Desk Companion Share**, and PC screenshots in **Pictures\Desk Companion**.
- The touchpad, keyboard and Live clicks can't control apps running as Administrator, and some anti-cheat games ignore simulated input.
- Fullscreen-exclusive games may show black in Live view and screenshots.
- Brightness control needs **DDC/CI** turned on in your monitor's own menu (most monitors have it on). Laptop screens aren't supported.
- The warm-screen filter uses the screen's colour ramp. If Windows Night light is on, the two can fight, so use one or the other.
- Resolution changes switch back by themselves after 15 seconds unless you tap **Keep**, so a mode your screen can't show won't leave you stuck.
- Wallpapers you send are saved in **Pictures\Desk Companion\Wallpapers**. The speed test uses Cloudflare's speed test servers and measures the PC's connection, not the tablet's.
- The Files tab has no delete button on purpose. Opening a program from it runs that program on the PC.
- **App updates** use winget (built into Windows 10/11 as *App Installer*). Some installers still show a Windows permission prompt on the PC.
- **Startup switches** work like Task Manager's. Apps installed for *all users* need admin rights to change, so those ones point you to Task Manager.
- The visualizer follows the PC's overall sound level, so it reacts to the beat and loudness rather than to individual frequencies.
- Soundboard sounds live in the `sounds` folder next to `server.py`. You can drop MP3/WAV files there too.

## Security
There's no password: **anyone on your home Wi-Fi who opens the address can control your PC**, including typing, clicking, shutting it down, reading the clipboard, **browsing and downloading your files, and watching your webcam**. Connections from outside your home network are always refused. Only run it on a home network you trust, and stop it (⚙ Settings → Stop, or close the window) when you don't need it.

## How it works
`server.py` is a single-file Python web server (standard library + ctypes for Win32/GDI+/SendInput, `pycaw` for the volume mixer). `dashboard.html` is the whole tablet app: plain HTML/CSS/JS with no build step. The touchpad uses a small built-in WebSocket for low latency, and the Live view is an MJPEG stream encoded with Windows' GDI+. The Discord panel talks to the Discord desktop app over its local RPC pipe, the Steam library is read from Steam's own `.acf` files, and *Start with Windows* adds a `pythonw` entry under `HKCU\…\Run`.

## License
MIT. See [LICENSE](LICENSE).
