"""
PC Control Panel (Desk Companion v4) - run this on your Windows PC, open the address it prints on your tablet.

Tabs on the tablet:
  Home     - clock, GPU load/temp, RAM, now playing (Spotify) with media + volume buttons
  Apps     - launch any shortcut from your Desktop (games, Steam, Discord...)
  Controls - lock / sleep / restart / shut down, PC screenshot, volume mixer per app
  Running  - see open windows and close (or force-close) them
  Touchpad - move the mouse, click, scroll and type on the PC
  Share    - send text/links/photos to the PC, get the PC clipboard and files
  Deck     - your own hotkey buttons (Discord mute, Game Bar, any key combo, links, apps)
  Live     - watch your PC screen on the tablet, tap to click
  Play     - how long you played each game, with an optional break reminder

Only uses Python's built-in modules plus psutil, pycaw and comtypes
(pycaw/comtypes are plain Python, so Smart App Control doesn't block them).
"""
import ctypes
import datetime as dt
import base64
import uuid
import hashlib
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import zlib
import collections
import math
import wave
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

import importlib.util
import ipaddress
import sys


def _ensure_packages():
    need = [pkg for pkg, mod in (("psutil", "psutil"), ("comtypes", "comtypes"), ("pycaw", "pycaw"))
            if importlib.util.find_spec(mod) is None]
    if need and os.name == "nt":
        print("First run - installing:", ", ".join(need))
        subprocess.run([sys.executable, "-m", "pip", "install", *need])


_ensure_packages()
import psutil  # noqa: E402

PORT = 8765
HERE = Path(__file__).resolve().parent
CONFIG_FILE = HERE / "config.json"
ICON_CACHE = HERE / "icon_cache"
IS_WIN = os.name == "nt"
CREATE_NO_WINDOW = 0x08000000

state = {"gpu": None, "ram": None, "cpu": None, "fps": None, "media": None, "power": None, "play": None,
         "net": None, "discord": None}
lock = threading.Lock()

# =========================================================================== Win32 setup

if IS_WIN:
    from ctypes import wintypes as W

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32")
    shell32 = ctypes.WinDLL("shell32")
    ole32 = ctypes.WinDLL("ole32")
    powrprof = ctypes.WinDLL("powrprof")
    try:
        dwmapi = ctypes.WinDLL("dwmapi")
    except OSError:
        dwmapi = None

    # real pixels on high-DPI screens (for screenshots)
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass

    H = ctypes.c_void_p  # any handle

    class ICONINFO(ctypes.Structure):
        _fields_ = [("fIcon", W.BOOL), ("xHotspot", W.DWORD), ("yHotspot", W.DWORD),
                    ("hbmMask", H), ("hbmColor", H)]

    class BITMAP(ctypes.Structure):
        _fields_ = [("bmType", W.LONG), ("bmWidth", W.LONG), ("bmHeight", W.LONG),
                    ("bmWidthBytes", W.LONG), ("bmPlanes", W.WORD), ("bmBitsPixel", W.WORD),
                    ("bmBits", ctypes.c_void_p)]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", W.DWORD), ("biWidth", W.LONG), ("biHeight", W.LONG),
                    ("biPlanes", W.WORD), ("biBitCount", W.WORD), ("biCompression", W.DWORD),
                    ("biSizeImage", W.DWORD), ("biXPelsPerMeter", W.LONG),
                    ("biYPelsPerMeter", W.LONG), ("biClrUsed", W.DWORD), ("biClrImportant", W.DWORD)]

    class BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", W.DWORD * 3)]

    class SHFILEINFOW(ctypes.Structure):
        _fields_ = [("hIcon", H), ("iIcon", ctypes.c_int), ("dwAttributes", W.DWORD),
                    ("szDisplayName", W.WCHAR * 260), ("szTypeName", W.WCHAR * 80)]

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", W.DWORD), ("Data2", W.WORD), ("Data3", W.WORD),
                    ("Data4", ctypes.c_ubyte * 8)]

    IID_IImageList = GUID(0x46EB5926, 0x582E, 0x4017,
                          (ctypes.c_ubyte * 8)(0x9F, 0xDF, 0xE8, 0x99, 0x8D, 0xAA, 0x09, 0x50))

    def _sig(fn, args, res):
        fn.argtypes, fn.restype = args, res

    _sig(user32.GetDC, [H], H)
    _sig(user32.ReleaseDC, [H, H], ctypes.c_int)
    _sig(user32.GetIconInfo, [H, ctypes.POINTER(ICONINFO)], W.BOOL)
    _sig(user32.DestroyIcon, [H], W.BOOL)
    _sig(user32.GetSystemMetrics, [ctypes.c_int], ctypes.c_int)
    _sig(user32.IsWindowVisible, [H], W.BOOL)
    _sig(user32.IsWindow, [H], W.BOOL)
    _sig(user32.GetWindow, [H, ctypes.c_uint], H)
    _sig(user32.GetWindowLongW, [H, ctypes.c_int], W.LONG)
    _sig(user32.GetWindowTextLengthW, [H], ctypes.c_int)
    _sig(user32.GetWindowTextW, [H, W.LPWSTR, ctypes.c_int], ctypes.c_int)
    _sig(user32.GetWindowThreadProcessId, [H, ctypes.POINTER(W.DWORD)], W.DWORD)
    _sig(user32.PostMessageW, [H, ctypes.c_uint, W.WPARAM, W.LPARAM], W.BOOL)
    _sig(user32.LockWorkStation, [], W.BOOL)
    _sig(gdi32.GetObjectW, [H, ctypes.c_int, ctypes.c_void_p], ctypes.c_int)
    _sig(gdi32.GetDIBits, [H, H, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p,
                           ctypes.POINTER(BITMAPINFO), ctypes.c_uint], ctypes.c_int)
    _sig(gdi32.DeleteObject, [H], W.BOOL)
    _sig(gdi32.CreateCompatibleDC, [H], H)
    _sig(gdi32.CreateCompatibleBitmap, [H, ctypes.c_int, ctypes.c_int], H)
    _sig(gdi32.SelectObject, [H, H], H)
    _sig(gdi32.DeleteDC, [H], W.BOOL)
    _sig(gdi32.SetStretchBltMode, [H, ctypes.c_int], ctypes.c_int)
    _sig(gdi32.SetBrushOrgEx, [H, ctypes.c_int, ctypes.c_int, ctypes.c_void_p], W.BOOL)
    _sig(gdi32.StretchBlt, [H, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                            H, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.DWORD], W.BOOL)
    _sig(shell32.SHGetFileInfoW, [W.LPCWSTR, W.DWORD, ctypes.POINTER(SHFILEINFOW),
                                  ctypes.c_uint, ctypes.c_uint], ctypes.c_void_p)
    _sig(shell32.SHGetImageList, [ctypes.c_int, ctypes.POINTER(GUID),
                                  ctypes.POINTER(ctypes.c_void_p)], ctypes.c_long)
    _sig(shell32.SHGetFolderPathW, [H, ctypes.c_int, H, W.DWORD, W.LPWSTR], ctypes.c_long)
    _sig(ole32.CoInitialize, [ctypes.c_void_p], ctypes.c_long)
    _sig(powrprof.SetSuspendState, [W.BOOLEAN, W.BOOLEAN, W.BOOLEAN], W.BOOLEAN)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _sig(kernel32.OpenFileMappingW, [W.DWORD, W.BOOL, W.LPCWSTR], H)
    _sig(kernel32.MapViewOfFile, [H, W.DWORD, W.DWORD, W.DWORD, ctypes.c_size_t], ctypes.c_void_p)
    _sig(kernel32.UnmapViewOfFile, [ctypes.c_void_p], W.BOOL)
    _sig(kernel32.CloseHandle, [H], W.BOOL)
    _sig(kernel32.GetTickCount, [], W.DWORD)
    _sig(kernel32.GlobalAlloc, [ctypes.c_uint, ctypes.c_size_t], H)
    _sig(kernel32.GlobalLock, [H], ctypes.c_void_p)
    _sig(kernel32.GlobalUnlock, [H], W.BOOL)
    _sig(kernel32.GlobalFree, [H], H)
    _sig(user32.GetForegroundWindow, [], H)
    _sig(user32.OpenClipboard, [H], W.BOOL)
    _sig(user32.CloseClipboard, [], W.BOOL)
    _sig(user32.EmptyClipboard, [], W.BOOL)
    _sig(user32.GetClipboardData, [ctypes.c_uint], H)
    _sig(user32.SetClipboardData, [ctypes.c_uint, H], H)

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", W.WORD), ("wScan", W.WORD), ("dwFlags", W.DWORD),
                    ("time", W.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", W.LONG), ("dy", W.LONG), ("mouseData", W.DWORD), ("dwFlags", W.DWORD),
                    ("time", W.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", W.DWORD), ("u", _INPUTUNION)]

    _sig(user32.SendInput, [ctypes.c_uint, ctypes.POINTER(INPUT), ctypes.c_int], ctypes.c_uint)
    _sig(user32.MapVirtualKeyW, [ctypes.c_uint, ctypes.c_uint], ctypes.c_uint)

    class RECT(ctypes.Structure):
        _fields_ = [("left", W.LONG), ("top", W.LONG), ("right", W.LONG), ("bottom", W.LONG)]

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", W.DWORD), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", W.DWORD)]

    class POINT(ctypes.Structure):
        _fields_ = [("x", W.LONG), ("y", W.LONG)]

    class CURSORINFO(ctypes.Structure):
        _fields_ = [("cbSize", W.DWORD), ("flags", W.DWORD), ("hCursor", H), ("ptScreenPos", POINT)]

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", W.DWORD)]

    MonitorEnumProc = ctypes.WINFUNCTYPE(W.BOOL, H, H, ctypes.POINTER(RECT), W.LPARAM)
    _sig(user32.EnumDisplayMonitors, [H, ctypes.c_void_p, MonitorEnumProc, W.LPARAM], W.BOOL)
    _sig(user32.GetMonitorInfoW, [H, ctypes.POINTER(MONITORINFO)], W.BOOL)
    _sig(user32.MonitorFromWindow, [H, W.DWORD], H)
    _sig(user32.GetWindowRect, [H, ctypes.POINTER(RECT)], W.BOOL)
    _sig(user32.GetCursorInfo, [ctypes.POINTER(CURSORINFO)], W.BOOL)
    _sig(user32.DrawIconEx, [H, ctypes.c_int, ctypes.c_int, H, ctypes.c_int, ctypes.c_int,
                             ctypes.c_uint, H, ctypes.c_uint], W.BOOL)
    _sig(user32.GetLastInputInfo, [ctypes.POINTER(LASTINPUTINFO)], W.BOOL)
    _sig(gdi32.BitBlt, [H, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                        H, ctypes.c_int, ctypes.c_int, W.DWORD], W.BOOL)
    _sig(ole32.CreateStreamOnHGlobal, [H, W.BOOL, ctypes.POINTER(ctypes.c_void_p)], ctypes.c_long)
    _sig(kernel32.GlobalSize, [H], ctypes.c_size_t)
    _sig(gdi32.CreateDCW, [W.LPCWSTR, W.LPCWSTR, W.LPCWSTR, ctypes.c_void_p], H)
    _sig(gdi32.SetDeviceGammaRamp, [H, ctypes.c_void_p], W.BOOL)
    _sig(kernel32.PeekNamedPipe, [H, ctypes.c_void_p, W.DWORD, ctypes.c_void_p, ctypes.POINTER(W.DWORD),
                                  ctypes.c_void_p], W.BOOL)
    _sig(user32.MessageBoxW, [H, W.LPCWSTR, W.LPCWSTR, ctypes.c_uint], ctypes.c_int)
    _sig(ole32.GetHGlobalFromStream, [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)], ctypes.c_long)

    try:
        gdiplus = ctypes.WinDLL("gdiplus")

        class GdiplusStartupInput(ctypes.Structure):
            _fields_ = [("GdiplusVersion", ctypes.c_uint32), ("DebugEventCallback", ctypes.c_void_p),
                        ("SuppressBackgroundThread", W.BOOL), ("SuppressExternalCodecs", W.BOOL)]

        class EncoderParameter(ctypes.Structure):
            _fields_ = [("Guid", GUID), ("NumberOfValues", ctypes.c_ulong), ("Type", ctypes.c_ulong),
                        ("Value", ctypes.c_void_p)]

        class EncoderParameters(ctypes.Structure):
            _fields_ = [("Count", ctypes.c_uint), ("Parameter", EncoderParameter * 1)]

        _sig(gdiplus.GdiplusStartup, [ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(GdiplusStartupInput),
                                      ctypes.c_void_p], ctypes.c_int)
        _sig(gdiplus.GdipCreateBitmapFromHBITMAP, [H, H, ctypes.POINTER(ctypes.c_void_p)], ctypes.c_int)
        _sig(gdiplus.GdipSaveImageToStream, [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(GUID),
                                             ctypes.POINTER(EncoderParameters)], ctypes.c_int)
        _sig(gdiplus.GdipDisposeImage, [ctypes.c_void_p], ctypes.c_int)
        _gdip_token = ctypes.c_size_t()
        _gsi = GdiplusStartupInput(1, None, False, False)
        HAVE_GDIPLUS = gdiplus.GdiplusStartup(ctypes.byref(_gdip_token), ctypes.byref(_gsi), None) == 0
        CLSID_JPEG = GUID(0x557CF401, 0x1A04, 0x11D3,
                          (ctypes.c_ubyte * 8)(0x9A, 0x73, 0x00, 0x00, 0xF8, 0x1E, 0xF3, 0x2E))
        ENC_QUALITY = GUID(0x1D5BE4B5, 0xFA4A, 0x452D,
                           (ctypes.c_ubyte * 8)(0x9C, 0xDD, 0x5D, 0xB3, 0x51, 0x05, 0xE7, 0xEB))
    except Exception as _e:
        print("GDI+ unavailable, live view will be slower:", _e)
        HAVE_GDIPLUS = False

    def special_folder(csidl):
        buf = ctypes.create_unicode_buffer(260)
        shell32.SHGetFolderPathW(None, csidl, None, 0, buf)
        return buf.value

# =========================================================================== PNG + images

def png_encode(w, h, rows):
    """rows: iterable of h byte-strings, each already RGBA (w*4) or RGB (w*3)."""
    rows = list(rows)
    color = 6 if len(rows[0]) == w * 4 else 2
    raw = b"".join(b"\x00" + bytes(r) for r in rows)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, color, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6))
            + chunk(b"IEND", b""))


def _dib(hdc, hbm, w, h, bpp):
    bmi = BITMAPINFO()
    hd = bmi.bmiHeader
    hd.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    hd.biWidth, hd.biHeight, hd.biPlanes, hd.biBitCount, hd.biCompression = w, -h, 1, bpp, 0
    stride = ((w * bpp + 31) // 32) * 4
    buf = ctypes.create_string_buffer(stride * h)
    gdi32.GetDIBits(hdc, hbm, 0, h, buf, ctypes.byref(bmi), 0)
    return buf.raw, stride


def hicon_to_png(hicon):
    ii = ICONINFO()
    if not user32.GetIconInfo(hicon, ctypes.byref(ii)):
        return None
    try:
        if not ii.hbmColor:
            return None
        bm = BITMAP()
        gdi32.GetObjectW(ii.hbmColor, ctypes.sizeof(bm), ctypes.byref(bm))
        w, h = bm.bmWidth, bm.bmHeight
        hdc = user32.GetDC(None)
        try:
            raw, _ = _dib(hdc, ii.hbmColor, w, h, 32)
            px = bytearray(raw)
            if not any(px[3::4]):  # old-style icon without alpha: use the mask
                mraw, _ = _dib(hdc, ii.hbmMask, w, h, 32)
                px[3::4] = bytes(0 if m else 255 for m in mraw[0::4])
        finally:
            user32.ReleaseDC(None, hdc)
    finally:
        if ii.hbmColor:
            gdi32.DeleteObject(ii.hbmColor)
        if ii.hbmMask:
            gdi32.DeleteObject(ii.hbmMask)

    px[0::4], px[2::4] = px[2::4], px[0::4]  # BGRA -> RGBA
    # crop to the visible part (jumbo icons of small images sit in a corner)
    rows = [px[y * w * 4:(y + 1) * w * 4] for y in range(h)]
    top = bottom = None
    left, right = w, 0
    for y, r in enumerate(rows):
        a = r[3::4]
        if any(a):
            top = y if top is None else top
            bottom = y
            s = a.lstrip(b"\x00")
            left = min(left, len(a) - len(s))
            right = max(right, len(a.rstrip(b"\x00")))
    if top is None:
        return None
    pad = 2
    top, bottom = max(0, top - pad), min(h - 1, bottom + pad)
    left, right = max(0, left - pad), min(w, right + pad)
    cw = right - left
    crop = [r[left * 4:right * 4] for r in rows[top:bottom + 1]]
    return png_encode(cw, len(crop), crop)


ICON_PATHS = {}  # id -> file path (only paths the server itself listed)
_icon_mem = {}


def path_id(path):
    return hashlib.sha1(str(path).lower().encode("utf-8")).hexdigest()[:12]


def register_icon(path):
    if not path:
        return None
    i = path_id(path)
    ICON_PATHS[i] = str(path)
    return i


def icon_png(icon_id):
    if icon_id in _icon_mem:
        return _icon_mem[icon_id]
    cached = ICON_CACHE / f"{icon_id}.png"
    if cached.exists():
        data = cached.read_bytes()
        _icon_mem[icon_id] = data
        return data
    path = ICON_PATHS.get(icon_id)
    if not path or not IS_WIN:
        return None
    data = None
    try:
        ole32.CoInitialize(None)
        sfi = SHFILEINFOW()
        if shell32.SHGetFileInfoW(path, 0, ctypes.byref(sfi), ctypes.sizeof(sfi), 0x4000):  # SHGFI_SYSICONINDEX
            for size in (4, 2):  # SHIL_JUMBO (256px), SHIL_EXTRALARGE (48px)
                il = ctypes.c_void_p()
                if shell32.SHGetImageList(size, ctypes.byref(IID_IImageList), ctypes.byref(il)) != 0 or not il.value:
                    continue
                vtbl = ctypes.cast(il, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
                get_icon = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_int, ctypes.c_uint,
                                              ctypes.POINTER(ctypes.c_void_p))(vtbl[10])
                release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])
                hicon = ctypes.c_void_p()
                hr = get_icon(il.value, sfi.iIcon, 0x1, ctypes.byref(hicon))  # ILD_TRANSPARENT
                release(il.value)
                if hr == 0 and hicon.value:
                    data = hicon_to_png(hicon.value)
                    user32.DestroyIcon(hicon.value)
                if data:
                    break
    except Exception as e:
        print("icon error:", path, e)
    if data:
        _icon_mem[icon_id] = data
        try:
            ICON_CACHE.mkdir(exist_ok=True)
            cached.write_bytes(data)
        except Exception:
            pass
    return data

# =========================================================================== config

def load_config():
    try:
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"pinned": [], "hidden": []}


def save_config(cfg):
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


config = load_config()
config.setdefault("pinned", [])
config.setdefault("hidden", [])
config.setdefault("weather", None)          # {"name": "...", "lat": .., "lon": ..} - set from the tablet
config.setdefault("break_minutes", 0)       # play-time break reminder, 0 = off
config.setdefault("theme", "rgb")
config.setdefault("clock24", True)
config.setdefault("rgb_anim", True)
config.pop("pin", None)                     # PIN lock was removed - clear old saved values
config.pop("tokens", None)
config.setdefault("timers", [])
config.setdefault("alarms", [])
config.setdefault("discord", {})
config.setdefault("sound_volume", {})       # per-sound volume 0-100
config.setdefault("gamemode_close", [])     # process names to close when game mode turns on
config.setdefault("gamemode", {"on": False})
config.setdefault("warm", 0)                # warm-screen filter 0-100
config.setdefault("ollama_url", "http://localhost:11434")
config.setdefault("ping_targets", [["Cloudflare", "1.1.1.1", 443], ["Google", "8.8.8.8", 443],
                                   ["Discord", "gateway.discord.gg", 443], ["Steam", "store.steampowered.com", 443],
                                   ["Epic Games", "www.epicgames.com", 443]])
config.setdefault("deck", [
    {"id": "d1", "label": "Discord mute", "icon": "🎙️", "color": "#5865F2", "type": "keys", "value": "ctrl+shift+m"},
    {"id": "d2", "label": "Discord deafen", "icon": "🎧", "color": "#5865F2", "type": "keys", "value": "ctrl+shift+d"},
    {"id": "d3", "label": "Record last 30s", "icon": "⏺️", "color": "#ff3b5c", "type": "keys", "value": "win+alt+g"},
    {"id": "d4", "label": "Game Bar", "icon": "🎮", "color": "#7cff4f", "type": "keys", "value": "win+g"},
    {"id": "d5", "label": "Snip screen", "icon": "✂️", "color": "#00e5ff", "type": "keys", "value": "win+shift+s"},
    {"id": "d6", "label": "Task Manager", "icon": "📊", "color": "#ffb020", "type": "keys", "value": "ctrl+shift+esc"},
    {"id": "d7", "label": "Show desktop", "icon": "🖥️", "color": "#a98bff", "type": "keys", "value": "win+d"},
    {"id": "d8", "label": "YouTube", "icon": "▶️", "color": "#ff2b2b", "type": "url", "value": "https://www.youtube.com"},
])

# =========================================================================== stats

def read_ram():
    vm = psutil.virtual_memory()
    return {"used_gb": round((vm.total - vm.available) / 1024 ** 3, 1),
            "total_gb": round(vm.total / 1024 ** 3, 1), "percent": round(vm.percent, 1)}


NVSMI = shutil.which("nvidia-smi") or r"C:\Windows\System32\nvidia-smi.exe"
HAVE_NVSMI = os.path.exists(NVSMI)


def gpu_nvidia():
    if not HAVE_NVSMI:
        return None
    try:
        out = subprocess.run(
            [NVSMI, "--query-gpu=name,utilization.gpu,temperature.gpu,memory.used,memory.total",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=3, creationflags=CREATE_NO_WINDOW if IS_WIN else 0)
        if out.returncode != 0 or not out.stdout.strip():
            return None
        name, util, temp, mu, mt = [x.strip() for x in out.stdout.strip().splitlines()[0].split(",")]
        return {"name": name, "load": float(util), "temp": float(temp),
                "vram_used_gb": round(float(mu) / 1024, 1), "vram_total_gb": round(float(mt) / 1024, 1)}
    except Exception:
        return None


def _num(v):
    m = re.match(r"\s*(-?\d+(?:[.,]\d+)?)", str(v or ""))
    return float(m.group(1).replace(",", ".")) if m else None


def lhm_read():
    """LibreHardwareMonitor (optional): returns (gpu dict or None, cpu temp or None)."""
    try:
        with urllib.request.urlopen("http://localhost:8085/data.json", timeout=1) as r:
            root = json.load(r)
    except Exception:
        return None, None
    gpus, cpu_temps = {}, []

    def walk(node, path):
        sid = node.get("SensorId") or ""
        parts = sid.strip("/").split("/")
        text, val = (node.get("Text") or "").lower(), _num(node.get("Value"))
        if sid.startswith("/gpu") and len(parts) >= 3 and val is not None:
            g = gpus.setdefault("/" + "/".join(parts[:2]),
                                {"name": path[2] if len(path) > 2 else "GPU", "kind": parts[0]})
            if parts[2] == "load" and (text == "gpu core" or "load" not in g):
                g["load"] = val
            elif parts[2] == "temperature" and (text == "gpu core" or "temp" not in g):
                g["temp"] = val
        elif "cpu" in (parts[0] if parts else "") and len(parts) >= 3 and parts[2] == "temperature" and val:
            cpu_temps.append((0 if ("package" in text or "tctl" in text) else 1, val))
        for c in node.get("Children") or []:
            walk(c, path + [node.get("Text") or ""])

    walk(root, [])
    gpu = None
    if gpus:
        gpu = sorted(gpus.values(), key=lambda g: (g["kind"] == "gpu-intel", "load" not in g))[0]
        gpu.pop("kind", None)
    cpu_temp = sorted(cpu_temps)[0][1] if cpu_temps else None
    return gpu, cpu_temp


def rtss_fps():
    """Live FPS from RivaTuner Statistics Server (installed with MSI Afterburner), if it's running."""
    if not IS_WIN:
        return None
    h = kernel32.OpenFileMappingW(4, False, "RTSSSharedMemoryV2")  # FILE_MAP_READ
    if not h:
        return None
    try:
        base = kernel32.MapViewOfFile(h, 4, 0, 0, 0)
        if not base:
            return None
        try:
            sig, _ver, esz, aoff, asz = struct.unpack("<5I", ctypes.string_at(base, 20))
            if sig != 0x52545353 or not esz or asz > 4096:
                return None
            fg = W.DWORD()
            user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(fg))
            now = kernel32.GetTickCount()
            best = None
            for i in range(asz):
                e = ctypes.string_at(base + aoff + i * esz, 284)
                pid = struct.unpack_from("<I", e, 0)[0]
                if not pid:
                    continue
                t0, t1, frames = struct.unpack_from("<3I", e, 268)
                if t1 <= t0 or not frames or (now - t1) & 0xFFFFFFFF > 3000:
                    continue
                fps = 1000.0 * frames / (t1 - t0)
                name = e[4:264].split(b"\0")[0].decode("utf-8", "ignore")
                name = re.sub(r"\.exe$", "", name.replace("\\", "/").rsplit("/", 1)[-1], flags=re.I)
                cand = (pid == fg.value, t1, {"fps": round(fps), "app": name})
                if best is None or cand[:2] > best[:2]:
                    best = cand
            return best[2] if best else None
        finally:
            kernel32.UnmapViewOfFile(base)
    finally:
        kernel32.CloseHandle(h)


HISTORY = collections.deque(maxlen=720)  # one sample every 5 s = last hour
_hist_tick = [0]


def stats_loop():
    psutil.cpu_percent(None)
    while True:
        try:
            g = gpu_nvidia()
            lg, cpu_temp = lhm_read()
            g = g or lg
            cpu = {"load": round(psutil.cpu_percent(None)), "temp": cpu_temp}
            try:
                fps = rtss_fps()
            except Exception:
                fps = None
            r = read_ram()
            with lock:
                state["gpu"], state["ram"], state["cpu"], state["fps"] = g, r, cpu, fps
            _hist_tick[0] += 1
            if _hist_tick[0] % 5 == 0:
                HISTORY.append([int(time.time()), (g or {}).get("load"), (g or {}).get("temp"), cpu["load"],
                                cpu["temp"], (fps or {}).get("fps"), r["percent"]])
        except Exception as e:
            print("stats error:", e)
        time.sleep(1)

# =========================================================================== media (Spotify)

VK = {"play_pause": 0xB3, "next": 0xB0, "prev": 0xB1, "vol_up": 0xAF, "vol_down": 0xAE, "mute": 0xAD}


def press_key(vk, times=1):
    for _ in range(times):
        ctypes.windll.user32.keybd_event(vk, 0, 1, 0)
        ctypes.windll.user32.keybd_event(vk, 0, 3, 0)


last_track = {"title": "", "artist": ""}


def spotify_window_titles():
    pids = {p.pid for p in psutil.process_iter(["name"])
            if (p.info["name"] or "").lower() == "spotify.exe"}
    if not pids:
        return None
    titles = []
    EnumProc = ctypes.WINFUNCTYPE(W.BOOL, H, W.LPARAM)

    def cb(hwnd, _):
        pid = W.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids:
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                t = buf.value
                if t.lower() not in ("default ime", "msctfime ui") and not t.startswith("GDI+"):
                    titles.append(t)
        return True

    user32.EnumWindows(EnumProc(cb), 0)
    return titles


def media_loop():
    while True:
        m = None
        try:
            titles = spotify_window_titles()
            if titles is not None:
                song = next((t for t in titles if " - " in t), None)
                if song:
                    artist, title = song.split(" - ", 1)
                    last_track.update(title=title, artist=artist)
                playing = bool(song)
                if last_track["title"]:
                    m = {"title": last_track["title"], "artist": last_track["artist"], "playing": playing,
                         "app": "Spotify"}
                else:
                    m = {"title": "Spotify is open", "artist": "Press play", "playing": False, "app": "Spotify"}
        except Exception as e:
            print("media error:", e)
        with lock:
            state["media"] = m
        time.sleep(1)


def media_cmd(cmd):
    if cmd in ("vol_up", "vol_down"):
        press_key(VK[cmd], 2)
    else:
        press_key(VK[cmd])

# =========================================================================== apps (launcher)

APP_EXT = {".lnk", ".url", ".exe", ".appref-ms"}
_apps = {}  # id -> path


def scan_apps():
    folders = []
    if IS_WIN:
        folders = [special_folder(0x10), special_folder(0x19)]  # user desktop, public desktop
    else:
        folders = [str(Path.home() / "Desktop")]
    apps, seen = [], set()
    for folder in folders:
        try:
            entries = list(Path(folder).iterdir())
        except Exception:
            continue
        for p in entries:
            if p.suffix.lower() not in APP_EXT or not p.is_file():
                continue
            name = p.stem
            if name.lower() in seen:
                continue
            seen.add(name.lower())
            aid = path_id(p)
            _apps[aid] = str(p)
            apps.append({"id": aid, "name": name, "icon": register_icon(p),
                         "pinned": name in config["pinned"], "hidden": name in config["hidden"]})
    pin_order = {n: i for i, n in enumerate(config["pinned"])}
    apps.sort(key=lambda a: (not a["pinned"], pin_order.get(a["name"], 0), a["name"].lower()))
    return apps


def launch_app(aid):
    path = _apps.get(aid)
    if not path:
        scan_apps()
        path = _apps.get(aid)
    if not path:
        return False
    os.startfile(path)
    return True

# =========================================================================== running windows

PROTECTED = {"explorer.exe", "csrss.exe", "winlogon.exe", "dwm.exe", "svchost.exe", "lsass.exe",
             "services.exe", "smss.exe", "wininit.exe", "system"}


def list_windows():
    out = []
    EnumProc = ctypes.WINFUNCTYPE(W.BOOL, H, W.LPARAM)

    def cb(hwnd, _):
        try:
            if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, 4):  # GW_OWNER
                return True
            if user32.GetWindowLongW(hwnd, -20) & 0x80:  # WS_EX_TOOLWINDOW
                return True
            if dwmapi:
                cloaked = ctypes.c_int(0)
                dwmapi.DwmGetWindowAttribute(H(hwnd), 14, ctypes.byref(cloaked), 4)
                if cloaked.value:
                    return True
            n = user32.GetWindowTextLengthW(hwnd)
            if not n:
                return True
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            title = buf.value
            if title in ("Program Manager", "Windows Input Experience"):
                return True
            pid = W.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            try:
                proc = psutil.Process(pid.value)
                pname, exe = proc.name(), proc.exe()
            except Exception:
                pname, exe = "?", None
            out.append({"hwnd": int(hwnd), "pid": pid.value, "title": title, "process": pname,
                        "icon": register_icon(exe), "protected": pname.lower() in PROTECTED})
        except Exception:
            pass
        return True

    user32.EnumWindows(EnumProc(cb), 0)
    return out


def close_window(hwnd, pid, force):
    if pid == os.getpid():
        return False, "That's Desk Companion itself"
    try:
        proc = psutil.Process(pid)
        if proc.name().lower() in PROTECTED and force:
            return False, "Windows system process - not closing that"
    except psutil.NoSuchProcess:
        return True, "Already closed"
    if force:
        proc.kill()
        return True, "Force-closed"
    if not user32.IsWindow(hwnd):
        return True, "Already closed"
    real = W.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(real))
    if real.value != pid:
        return False, "Window changed - refresh"
    user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
    return True, "Asked it to close"

# =========================================================================== power

power_timer = {"action": None, "at": 0}


def power(action):
    if action == "lock":
        user32.LockWorkStation()
    elif action == "sleep":
        threading.Timer(1.5, lambda: powrprof.SetSuspendState(False, False, False)).start()
    elif action in ("restart", "shutdown"):
        flag = "/r" if action == "restart" else "/s"
        subprocess.run(["shutdown", flag, "/t", "15"], creationflags=CREATE_NO_WINDOW)
        power_timer.update(action=action, at=time.time() + 15)
    elif action == "cancel":
        subprocess.run(["shutdown", "/a"], creationflags=CREATE_NO_WINDOW)
        power_timer.update(action=None, at=0)
    else:
        return False
    return True


def power_state():
    if power_timer["action"] and power_timer["at"] > time.time():
        return {"action": power_timer["action"], "seconds": round(power_timer["at"] - time.time())}
    return None

# =========================================================================== screenshot

last_shot = {"png": None, "file": None}


def take_screenshot(max_w=2560):
    x, y = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
    w, h = user32.GetSystemMetrics(78), user32.GetSystemMetrics(79)
    scale = min(1.0, max_w / w)
    dw, dh = int(w * scale), int(h * scale)
    sdc = user32.GetDC(None)
    mdc = gdi32.CreateCompatibleDC(sdc)
    bmp = gdi32.CreateCompatibleBitmap(sdc, dw, dh)
    old = gdi32.SelectObject(mdc, bmp)
    gdi32.SetStretchBltMode(mdc, 4)  # HALFTONE
    gdi32.SetBrushOrgEx(mdc, 0, 0, None)
    gdi32.StretchBlt(mdc, 0, 0, dw, dh, sdc, x, y, w, h, 0x00CC0020 | 0x40000000)
    gdi32.SelectObject(mdc, old)
    raw, stride = _dib(sdc, bmp, dw, dh, 24)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(None, sdc)

    def rows():
        for r in range(dh):
            bgr = raw[r * stride:r * stride + dw * 3]
            rgb = bytearray(bgr)
            rgb[0::3], rgb[2::3] = bgr[2::3], bgr[0::3]
            yield rgb

    png = png_encode(dw, dh, rows())
    folder = Path(special_folder(0x27)) / "Desk Companion"  # Pictures
    folder.mkdir(parents=True, exist_ok=True)
    name = dt.datetime.now().strftime("Screenshot %Y-%m-%d %H-%M-%S.png")
    (folder / name).write_bytes(png)
    last_shot.update(png=png, file=str(folder / name))
    return str(folder / name)

# =========================================================================== volume mixer (pycaw)

HAVE_AUDIO = False
audio_pool = None
try:
    import comtypes
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    audio_pool = ThreadPoolExecutor(max_workers=1, initializer=comtypes.CoInitialize)
    HAVE_AUDIO = True
except Exception as e:
    print("Volume mixer unavailable (", e, ") - run: py -m pip install pycaw comtypes")


def _endpoint():
    dev = AudioUtilities.GetSpeakers()
    ev = getattr(dev, "EndpointVolume", None)
    if ev is None:
        iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        ev = ctypes.cast(iface, ctypes.POINTER(IAudioEndpointVolume))
    return ev


def _audio_read():
    ev = _endpoint()
    master = {"level": round(ev.GetMasterVolumeLevelScalar(), 3), "muted": bool(ev.GetMute())}
    apps = {}
    for s in AudioUtilities.GetAllSessions():
        try:
            if not s.Process:
                continue
            name = s.Process.name()
            vol = s.SimpleAudioVolume
            if name not in apps:
                try:
                    exe = s.Process.exe()
                except Exception:
                    exe = None
                apps[name] = {"name": name, "label": re.sub(r"\.exe$", "", name, flags=re.I),
                              "level": round(vol.GetMasterVolume(), 3), "muted": bool(vol.GetMute()),
                              "icon": register_icon(exe)}
        except Exception:
            continue
    return {"master": master, "apps": sorted(apps.values(), key=lambda a: a["label"].lower())}


def _audio_set(target, level=None, muted=None):
    if target == "__master__":
        ev = _endpoint()
        if level is not None:
            ev.SetMasterVolumeLevelScalar(max(0.0, min(1.0, float(level))), None)
        if muted is not None:
            ev.SetMute(1 if muted else 0, None)
        return True
    done = False
    for s in AudioUtilities.GetAllSessions():
        try:
            match = bool(s.Process) and s.Process.name() == target
        except Exception:
            match = False
        if match:
            vol = s.SimpleAudioVolume
            if level is not None:
                vol.SetMasterVolume(max(0.0, min(1.0, float(level))), None)
            if muted is not None:
                vol.SetMute(1 if muted else 0, None)
            done = True
    return done


def audio_call(fn, *args, **kw):
    if not HAVE_AUDIO:
        return None
    return audio_pool.submit(fn, *args, **kw).result(timeout=5)

# =========================================================================== touchpad + keyboard

def _send_inputs(items):
    arr = (INPUT * len(items))(*items)
    user32.SendInput(len(items), arr, ctypes.sizeof(INPUT))


def _mouse(flags, dx=0, dy=0, data=0):
    _send_inputs([INPUT(type=0, u=_INPUTUNION(mi=MOUSEINPUT(dx=dx, dy=dy, mouseData=data & 0xFFFFFFFF,
                                                            dwFlags=flags)))])


EXTENDED_VKS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B, 0x5C, 0x5D, 0x6F, 0x90,
                0xA3, 0xA5, 0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB2, 0xB3, 0x2C}


def _key(vk, up=False):
    scan = user32.MapVirtualKeyW(vk, 0) & 0xFF
    flags = (2 if up else 0) | (1 if vk in EXTENDED_VKS else 0)
    return INPUT(type=1, u=_INPUTUNION(ki=KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags)))


def type_text(text):
    items = []
    units = text.replace("\r\n", "\n").encode("utf-16-le")
    for i in range(0, len(units), 2):
        code = units[i] | (units[i + 1] << 8)
        if code == 10:  # newline -> Enter key
            items += [_key(0x0D), _key(0x0D, True)]
            continue
        for up in (False, True):
            items.append(INPUT(type=1, u=_INPUTUNION(ki=KEYBDINPUT(wScan=code, dwFlags=4 | (2 if up else 0)))))
    for i in range(0, len(items), 200):
        _send_inputs(items[i:i + 200])


KEYS = {"enter": [0x0D], "backspace": [0x08], "tab": [0x09], "esc": [0x1B], "space": [0x20],
        "left": [0x25], "up": [0x26], "right": [0x27], "down": [0x28], "delete": [0x2E],
        "win": [0x5B], "alttab": [0x12, 0x09], "copy": [0x11, 0x43], "paste": [0x11, 0x56],
        "undo": [0x11, 0x5A], "selectall": [0x11, 0x41], "taskmgr": [0x11, 0x10, 0x1B],
        "desktop": [0x5B, 0x44], "f11": [0x7A]}


VK_NAMES = {"ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "windows": 0x5B,
            "enter": 0x0D, "return": 0x0D, "esc": 0x1B, "escape": 0x1B, "tab": 0x09, "space": 0x20,
            "backspace": 0x08, "delete": 0x2E, "del": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23,
            "pageup": 0x21, "pagedown": 0x22, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
            "printscreen": 0x2C, "prtsc": 0x2C, "pause": 0x13, "capslock": 0x14, "numlock": 0x90,
            "volumeup": 0xAF, "volumedown": 0xAE, "volumemute": 0xAD, "mute": 0xAD, "playpause": 0xB3,
            "nexttrack": 0xB0, "prevtrack": 0xB1, "stop": 0xB2, "minus": 0xBD, "-": 0xBD, "equal": 0xBB,
            "=": 0xBB, "plus": 0xBB, "comma": 0xBC, ",": 0xBC, "period": 0xBE, ".": 0xBE, "slash": 0xBF,
            "/": 0xBF, "backquote": 0xC0, "`": 0xC0, "semicolon": 0xBA, ";": 0xBA, "quote": 0xDE, "'": 0xDE,
            "[": 0xDB, "]": 0xDD, "backslash": 0xDC, "\\": 0xDC}
VK_NAMES.update({chr(c).lower(): c for c in range(0x41, 0x5B)})
VK_NAMES.update({str(d): 0x30 + d for d in range(10)})
VK_NAMES.update({f"f{n}": 0x6F + n for n in range(1, 25)})
VK_NAMES.update({f"num{d}": 0x60 + d for d in range(10)})


def parse_keys(spec):
    vks = []
    for tok in re.split(r"\s*\+\s*", str(spec).strip().lower()):
        if not tok:
            continue
        if tok not in VK_NAMES:
            raise ValueError(f"Unknown key: {tok}")
        vks.append(VK_NAMES[tok])
    if not vks:
        raise ValueError("No keys")
    return vks


def press_keys(spec):
    vks = parse_keys(spec)
    _send_inputs([_key(v) for v in vks] + [_key(v, True) for v in reversed(vks)])


def press_combo(name):
    vks = KEYS.get(name)
    if not vks:
        return False
    _send_inputs([_key(v) for v in vks] + [_key(v, True) for v in reversed(vks)])
    return True


def handle_input(msg):
    t = msg.get("t")
    if t == "m":
        _mouse(0x0001, int(msg.get("x", 0)), int(msg.get("y", 0)))
    elif t == "s":
        if msg.get("y"):
            _mouse(0x0800, data=int(msg["y"]))
        if msg.get("x"):
            _mouse(0x1000, data=int(msg["x"]))
    elif t == "c":
        down, up = (0x0008, 0x0010) if msg.get("b") == "right" else (0x0002, 0x0004)
        _mouse(down)
        _mouse(up)
    elif t == "d":
        _mouse(0x0002)
    elif t == "u":
        _mouse(0x0004)
    elif t == "text":
        type_text(str(msg.get("v", ""))[:5000])
    elif t == "key":
        press_combo(msg.get("k"))
    elif t == "combo":
        press_keys(str(msg.get("k", "")))

# =========================================================================== share (clipboard + files)

SHARE_DIR = None


def share_dir():
    global SHARE_DIR
    if SHARE_DIR is None:
        desk = special_folder(0x10) if IS_WIN else str(Path.home() / "Desktop")
        SHARE_DIR = Path(desk) / "Desk Companion Share"
    SHARE_DIR.mkdir(parents=True, exist_ok=True)
    return SHARE_DIR


def _open_clipboard():
    for _ in range(20):
        if user32.OpenClipboard(None):
            return True
        time.sleep(0.05)
    return False


def clip_get():
    if not _open_clipboard():
        return None
    try:
        h = user32.GetClipboardData(13)  # CF_UNICODETEXT
        if not h:
            return ""
        p = kernel32.GlobalLock(h)
        try:
            return ctypes.wstring_at(p) if p else ""
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


def clip_set(text):
    buf = ctypes.create_unicode_buffer(text)
    size = ctypes.sizeof(buf)
    h = kernel32.GlobalAlloc(0x0002, size)  # GMEM_MOVEABLE
    p = kernel32.GlobalLock(h)
    ctypes.memmove(p, buf, size)
    kernel32.GlobalUnlock(h)
    if not _open_clipboard():
        kernel32.GlobalFree(h)
        return False
    try:
        user32.EmptyClipboard()
        if not user32.SetClipboardData(13, h):
            kernel32.GlobalFree(h)
            return False
        return True
    finally:
        user32.CloseClipboard()


IMG_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}


def list_files():
    out = []
    for f in share_dir().iterdir():
        if f.is_file() and not f.name.startswith("~"):
            st = f.stat()
            out.append({"name": f.name, "size": st.st_size, "mtime": st.st_mtime,
                        "image": f.suffix.lower() in IMG_EXT})
    out.sort(key=lambda x: -x["mtime"])
    return out


def safe_file(name):
    name = Path(str(name)).name
    f = share_dir() / name
    return f if name and f.is_file() else None


def unique_path(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", Path(str(name)).name).strip(" .") or "file"
    f = share_dir() / name
    stem, suf, n = f.stem, f.suffix, 2
    while f.exists():
        f = share_dir() / f"{stem} ({n}){suf}"
        n += 1
    return f

# =========================================================================== deck (custom buttons)

DECK_TYPES = {"keys", "url", "app", "text", "media", "steam", "macro", "sound"}
STEP_TYPES = {"keys", "url", "app", "text", "media", "steam", "wait", "volume", "sound"}


def run_action(t, v):
    v = str(v)
    if t == "keys":
        press_keys(v)
    elif t == "url":
        if not re.match(r"^https?://", v, re.I):
            return False, "Links must start with http:// or https://"
        os.startfile(v)
    elif t == "app":
        apps = scan_apps()
        a = next((a for a in apps if a["name"].lower() == v.lower()), None) or \
            next((a for a in apps if v.lower() in a["name"].lower()), None)
        if not a:
            return False, f"No Desktop shortcut called '{v}'"
        launch_app(a["id"])
    elif t == "text":
        type_text(v)
    elif t == "media":
        if v not in VK:
            return False, "Unknown media action"
        media_cmd(v)
    elif t == "steam":
        if not v.isdigit():
            return False, "Steam app id must be a number"
        os.startfile(f"steam://rungameid/{v}")
    elif t == "wait":
        time.sleep(min(max(float(v or 0), 0), 120))
    elif t == "sound":
        if not sound_file(v):
            return False, f"No sound called '{v}'"
        play_sound(v)
    elif t == "volume":
        lvl = min(max(float(v or 0), 0), 100) / 100
        if audio_call(_audio_set, "__master__", lvl, None) is None:
            return False, "Volume control unavailable"
    else:
        return False, "Unknown action"
    return True, "Done"


def run_deck(bid):
    btn = next((b for b in config["deck"] if b.get("id") == bid), None)
    if not btn:
        return False, "Button not found"
    if btn.get("type") == "macro":
        steps = btn.get("steps") or []

        def go():
            for st in steps:
                try:
                    ok, msg = run_action(st.get("type"), st.get("value", ""))
                    if not ok:
                        print("macro step failed:", msg)
                except Exception as e:
                    print("macro step error:", e)
                time.sleep(0.15)
        threading.Thread(target=go, daemon=True).start()
        return True, btn.get("label", "Macro")
    ok, msg = run_action(btn.get("type"), btn.get("value", ""))
    return ok, (btn.get("label", "Done") if ok else msg)


def save_deck(items):
    clean = []
    for i, b in enumerate(items[:60]):
        t = b.get("type")
        if t not in DECK_TYPES:
            raise ValueError("bad type")
        if t == "keys":
            parse_keys(b.get("value", ""))  # validates
        item = {"id": str(b.get("id") or f"b{int(time.time() * 1000)}{i}")[:40],
                "label": str(b.get("label", ""))[:40], "icon": str(b.get("icon", ""))[:8],
                "color": str(b.get("color", "#00e5ff"))[:20], "type": t,
                "value": str(b.get("value", ""))[:2000]}
        if t == "macro":
            steps = []
            for st in (b.get("steps") or [])[:40]:
                if st.get("type") not in STEP_TYPES:
                    raise ValueError("bad step type")
                if st["type"] == "keys":
                    parse_keys(st.get("value", ""))
                steps.append({"type": st["type"], "value": str(st.get("value", ""))[:2000]})
            if not steps:
                raise ValueError("A macro needs at least one step")
            item["steps"] = steps
        clean.append(item)
    config["deck"] = clean
    save_config(config)

# =========================================================================== live screen view

def list_monitors():
    mons = []

    def cb(hmon, _hdc, _rect, _lp):
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            r = mi.rcMonitor
            mons.append({"x": r.left, "y": r.top, "w": r.right - r.left, "h": r.bottom - r.top,
                         "primary": bool(mi.dwFlags & 1)})
        return True

    user32.EnumDisplayMonitors(None, None, MonitorEnumProc(cb), 0)
    mons.sort(key=lambda m: (not m["primary"], m["x"], m["y"]))
    for i, m in enumerate(mons):
        m["i"] = i
    return mons


def _istream_call(stream, index, restype, *argtypes):
    vtbl = ctypes.cast(stream, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtbl[index])


def _hbitmap_to_jpeg(hbm, quality):
    bmp = ctypes.c_void_p()
    if gdiplus.GdipCreateBitmapFromHBITMAP(hbm, None, ctypes.byref(bmp)) != 0:
        return None
    stream = ctypes.c_void_p()
    try:
        if ole32.CreateStreamOnHGlobal(None, True, ctypes.byref(stream)) != 0:
            return None
        q = ctypes.c_ulong(int(quality))
        params = EncoderParameters()
        params.Count = 1
        params.Parameter[0].Guid = ENC_QUALITY
        params.Parameter[0].NumberOfValues = 1
        params.Parameter[0].Type = 4  # EncoderParameterValueTypeLong
        params.Parameter[0].Value = ctypes.cast(ctypes.byref(q), ctypes.c_void_p)
        if gdiplus.GdipSaveImageToStream(bmp, stream, ctypes.byref(CLSID_JPEG), ctypes.byref(params)) != 0:
            return None
        pos = ctypes.c_ulonglong()
        seek = _istream_call(stream.value, 5, ctypes.c_long, ctypes.c_longlong, W.DWORD,
                             ctypes.POINTER(ctypes.c_ulonglong))
        seek(stream.value, 0, 1, ctypes.byref(pos))  # STREAM_SEEK_CUR -> bytes written
        hg = ctypes.c_void_p()
        ole32.GetHGlobalFromStream(stream, ctypes.byref(hg))
        p = kernel32.GlobalLock(hg)
        try:
            return ctypes.string_at(p, min(pos.value, kernel32.GlobalSize(hg)))
        finally:
            kernel32.GlobalUnlock(hg)
    finally:
        if stream.value:
            _istream_call(stream.value, 2, ctypes.c_ulong)(stream.value)
        gdiplus.GdipDisposeImage(bmp)


def capture_frame(mon, width=1280, quality=60):
    """Grab one monitor (with the mouse cursor), scale it, return (bytes, mime)."""
    x, y, w, h = mon["x"], mon["y"], mon["w"], mon["h"]
    scale = min(1.0, width / w)
    dw, dh = max(1, int(w * scale)), max(1, int(h * scale))
    sdc = user32.GetDC(None)
    full_dc, small_dc = gdi32.CreateCompatibleDC(sdc), gdi32.CreateCompatibleDC(sdc)
    full_bm, small_bm = gdi32.CreateCompatibleBitmap(sdc, w, h), gdi32.CreateCompatibleBitmap(sdc, dw, dh)
    o1, o2 = gdi32.SelectObject(full_dc, full_bm), gdi32.SelectObject(small_dc, small_bm)
    try:
        gdi32.BitBlt(full_dc, 0, 0, w, h, sdc, x, y, 0x00CC0020)
        ci = CURSORINFO()
        ci.cbSize = ctypes.sizeof(CURSORINFO)
        if user32.GetCursorInfo(ctypes.byref(ci)) and ci.flags & 1 and ci.hCursor:
            ii = ICONINFO()
            hx = hy = 0
            if user32.GetIconInfo(ci.hCursor, ctypes.byref(ii)):
                hx, hy = ii.xHotspot, ii.yHotspot
                for hb in (ii.hbmColor, ii.hbmMask):
                    if hb:
                        gdi32.DeleteObject(hb)
            user32.DrawIconEx(full_dc, ci.ptScreenPos.x - x - hx, ci.ptScreenPos.y - y - hy,
                              ci.hCursor, 0, 0, 0, None, 3)
        gdi32.SetStretchBltMode(small_dc, 4)
        gdi32.SetBrushOrgEx(small_dc, 0, 0, None)
        gdi32.StretchBlt(small_dc, 0, 0, dw, dh, full_dc, 0, 0, w, h, 0x00CC0020)
    finally:
        gdi32.SelectObject(full_dc, o1)
        gdi32.SelectObject(small_dc, o2)
        gdi32.DeleteObject(full_bm)
        gdi32.DeleteDC(full_dc)
        gdi32.DeleteDC(small_dc)
    try:
        if HAVE_GDIPLUS:
            data = _hbitmap_to_jpeg(small_bm, quality)
            if data:
                return data, "image/jpeg"
        raw, stride = _dib(sdc, small_bm, dw, dh, 24)
    finally:
        gdi32.DeleteObject(small_bm)
        user32.ReleaseDC(None, sdc)

    def rows():
        for r in range(dh):
            bgr = raw[r * stride:r * stride + dw * 3]
            rgb = bytearray(bgr)
            rgb[0::3], rgb[2::3] = bgr[2::3], bgr[0::3]
            yield rgb
    return png_encode(dw, dh, rows()), "image/png"


def click_at(mon_i, fx, fy, button="left", double=False):
    mons = list_monitors()
    m = mons[min(max(int(mon_i), 0), len(mons) - 1)]
    x = m["x"] + min(max(float(fx), 0.0), 1.0) * (m["w"] - 1)
    y = m["y"] + min(max(float(fy), 0.0), 1.0) * (m["h"] - 1)
    vx, vy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
    vw, vh = user32.GetSystemMetrics(78), user32.GetSystemMetrics(79)
    ax = int(round((x - vx) * 65535 / max(vw - 1, 1)))
    ay = int(round((y - vy) * 65535 / max(vh - 1, 1)))
    _mouse(0x0001 | 0x8000 | 0x4000, ax, ay)  # MOVE | ABSOLUTE | VIRTUALDESK
    if button == "none":
        return
    down, up = (0x0008, 0x0010) if button == "right" else (0x0002, 0x0004)
    for _ in range(2 if double else 1):
        _mouse(down)
        _mouse(up)

# =========================================================================== play-time tracker

PLAY_FILE = HERE / "playtime.json"
GAME_PATH_HINTS = ("steamapps", "epic games", "riot games", "xboxgames", "roblox", "ea games", "ubisoft",
                   "battle.net", "gog galaxy", "\\games\\", "minecraft", "curseforge", "modrinth")
NOT_GAMES = {"explorer.exe", "chrome.exe", "msedge.exe", "firefox.exe", "zen.exe", "opera.exe", "brave.exe",
             "discord.exe", "spotify.exe", "code.exe", "cursor.exe", "idea64.exe", "pycharm64.exe",
             "windowsterminal.exe", "cmd.exe", "powershell.exe", "python.exe", "pythonw.exe", "py.exe",
             "steam.exe", "steamwebhelper.exe", "epicgameslauncher.exe", "obs64.exe", "applicationframehost.exe",
             "searchhost.exe", "shellexperiencehost.exe", "startmenuexperiencehost.exe", "claude.exe",
             "whatsapp.exe", "notepad.exe", "taskmgr.exe", "lockapp.exe", "vlc.exe", "curseforge.exe",
             "modrinth app.exe", "minecraftlauncher.exe", "robloxstudiobeta.exe", "mcreator.exe"}
FRIENDLY = {"fortniteclient-win64-shipping": "Fortnite", "robloxplayerbeta": "Roblox",
            "bloonstd6": "Bloons TD 6", "geometrydash": "Geometry Dash", "cities": "Cities: Skylines",
            "fallguys_client_game": "Fall Guys", "among us": "Among Us", "valorant-win64-shipping": "Valorant",
            "rocketleague": "Rocket League", "cs2": "Counter-Strike 2"}
_desc_cache = {}


def file_description(exe):
    if exe in _desc_cache:
        return _desc_cache[exe]
    desc = ""
    try:
        ver = ctypes.WinDLL("version")
        n = ver.GetFileVersionInfoSizeW(exe, None)
        if n:
            buf = ctypes.create_string_buffer(n)
            if ver.GetFileVersionInfoW(exe, 0, n, buf):
                p, ln = ctypes.c_void_p(), ctypes.c_uint()
                if ver.VerQueryValueW(buf, "\\VarFileInfo\\Translation", ctypes.byref(p), ctypes.byref(ln)) and ln.value >= 4:
                    lang, cp = struct.unpack("<HH", ctypes.string_at(p.value, 4))
                    key = f"\\StringFileInfo\\{lang:04x}{cp:04x}\\FileDescription"
                    if ver.VerQueryValueW(buf, key, ctypes.byref(p), ctypes.byref(ln)) and ln.value:
                        desc = ctypes.wstring_at(p.value).strip()
    except Exception:
        pass
    _desc_cache[exe] = desc
    return desc


def game_identity(hwnd):
    """Returns (display name, exe path) if the foreground window looks like a game, else None."""
    pid = W.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    try:
        proc = psutil.Process(pid.value)
        pname, exe = proc.name(), proc.exe()
    except Exception:
        return None
    low, stem = pname.lower(), re.sub(r"\.exe$", "", pname, flags=re.I)
    n = user32.GetWindowTextLengthW(hwnd)
    tbuf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, tbuf, n + 1)
    title = tbuf.value
    if low in ("javaw.exe", "java.exe"):
        return ("Minecraft", exe) if "minecraft" in title.lower() else None
    if low in NOT_GAMES:
        return None
    is_game = low in [g.lower() for g in config.get("extra_games", [])] or \
        any(h in exe.lower() for h in GAME_PATH_HINTS)
    if not is_game:  # fullscreen window = probably a game
        r, mi = RECT(), MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if user32.GetWindowRect(hwnd, ctypes.byref(r)) and \
                user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, 2), ctypes.byref(mi)):
            mr = mi.rcMonitor
            is_game = (r.left, r.top, r.right, r.bottom) == (mr.left, mr.top, mr.right, mr.bottom)
    if not is_game:
        return None
    name = FRIENDLY.get(stem.lower()) or file_description(exe) or stem
    if name.lower().endswith((".exe", "-win64-shipping")) or len(name) > 40:
        name = stem
    return name, exe


def load_play():
    try:
        return json.loads(PLAY_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"days": {}, "exe": {}}


play = load_play()
play.setdefault("days", {})
play.setdefault("exe", {})
play_session = {"game": None, "start": 0.0, "last": 0.0}


def playtime_loop():
    step, last_save = 5, time.time()
    while True:
        time.sleep(step)
        try:
            now = time.time()
            hwnd = user32.GetForegroundWindow()
            ident = game_identity(hwnd) if hwnd else None
            if ident:
                name, exe = ident
                day = dt.date.today().isoformat()
                d = play["days"].setdefault(day, {})
                d[name] = d.get(name, 0) + step
                play["exe"][name] = exe
                if play_session["game"] != name or now - play_session["last"] > 120:
                    play_session.update(game=name, start=now)
                play_session["last"] = now
            playing = play_session["game"] and now - play_session["last"] < 30
            today = play["days"].get(dt.date.today().isoformat(), {})
            info = {"game": play_session["game"] if playing else None,
                    "session_min": int((now - play_session["start"]) / 60) if playing else 0,
                    "session_start": play_session["start"] if playing else 0,
                    "today_min": int(sum(today.values()) / 60),
                    "break_minutes": config.get("break_minutes", 0)}
            with lock:
                state["play"] = info
            if now - last_save > 60:
                PLAY_FILE.write_text(json.dumps(play), encoding="utf-8")
                last_save = now
        except Exception as e:
            print("play-time error:", e)


def playtime_report():
    today = dt.date.today()
    days = []
    week = {}
    for k in range(6, -1, -1):
        d = (today - dt.timedelta(days=k)).isoformat()
        games = play["days"].get(d, {})
        days.append({"date": d, "minutes": int(sum(games.values()) / 60)})
        for g, sec in games.items():
            week[g] = week.get(g, 0) + sec

    def rows(dct):
        return sorted([{"name": g, "minutes": int(sec / 60), "icon": register_icon(play["exe"].get(g))}
                       for g, sec in dct.items() if sec >= 60], key=lambda r: -r["minutes"])

    return {"today": rows(play["days"].get(today.isoformat(), {})), "week": rows(week), "days": days,
            "break_minutes": config.get("break_minutes", 0)}

# =========================================================================== home-network guard

CGNAT = ipaddress.ip_network("100.64.0.0/10")


def is_remote(ip):
    """True for anything that isn't this PC or the home network."""
    try:
        a = ipaddress.ip_address(str(ip).split("%")[0])
    except ValueError:
        return True
    if getattr(a, "ipv4_mapped", None):
        a = a.ipv4_mapped
    if a.is_loopback:
        return False
    if a.version == 4 and a in CGNAT:
        return True
    return not a.is_private



# =========================================================================== Steam library

def _vdf(text):
    root, stack, key = {}, None, None
    stack = [root]
    for s_, br in re.findall(r'"((?:[^"\\]|\\.)*)"|([{}])', text):
        if br == "{":
            d = {}
            stack[-1][key if key is not None else ""] = d
            stack.append(d)
            key = None
        elif br == "}":
            if len(stack) > 1:
                stack.pop()
            key = None
        else:
            s_ = s_.replace("\\\\", "\\")
            if key is None:
                key = s_
            else:
                stack[-1][key] = s_
                key = None
    return root


STEAM_SKIP = {"228980", "1070560", "1391110", "1628350", "961940", "1493710", "2180100", "250820"}
_steam_cache = {"t": 0, "games": []}


def steam_path():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            return Path(winreg.QueryValueEx(k, "SteamPath")[0])
    except Exception:
        for c in (r"C:\Program Files (x86)\Steam", r"C:\Program Files\Steam"):
            if Path(c).exists():
                return Path(c)
    return None


def steam_games():
    if time.time() - _steam_cache["t"] < 60:
        return _steam_cache["games"]
    games, root = [], steam_path()
    if root:
        libs = {root}
        try:
            lf = _vdf((root / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="ignore"))
            folders = lf.get("libraryfolders") or lf.get("LibraryFolders") or {}
            for v in folders.values():
                pth = v.get("path") if isinstance(v, dict) else v
                if pth:
                    libs.add(Path(pth))
        except Exception:
            pass
        seen = set()
        for lib in libs:
            for acf in (lib / "steamapps").glob("appmanifest_*.acf"):
                try:
                    a = _vdf(acf.read_text(encoding="utf-8", errors="ignore")).get("AppState", {})
                except Exception:
                    continue
                aid, name = a.get("appid", ""), a.get("name", "")
                if not aid or aid in seen or aid in STEAM_SKIP or \
                        re.search(r"redistributable|proton|steam linux runtime|steamworks", name, re.I):
                    continue
                seen.add(aid)
                games.append({"appid": aid, "name": name, "last": int(a.get("LastPlayed", 0) or 0),
                              "size_gb": round(int(a.get("SizeOnDisk", 0) or 0) / 1024 ** 3, 1)})
    games.sort(key=lambda g: (-g["last"], g["name"].lower()))
    _steam_cache.update(t=time.time(), games=games)
    return games

# =========================================================================== Discord voice (local RPC)

class DiscordRPC:
    """Talks to the Discord desktop app over its local IPC pipe (needs your own Discord app id + secret)."""

    def __init__(self):
        self.f = None
        self.h = None
        self.out = []
        self.status = {"status": "setup", "message": "Add your Discord app id in Settings"}
        self.me = {"mute": False, "deaf": False}
        self.channel = None
        self.members = {}
        self.speaking = set()
        self.pending = {}
        self.lock = threading.Lock()

    def snapshot(self):
        with self.lock:
            mem = []
            for m in self.members.values():
                mem.append(dict(m, speaking=m["id"] in self.speaking))
            return dict(self.status, me=self.me, channel=self.channel,
                        members=sorted(mem, key=lambda m: m["name"].lower()))

    # --- framing ---
    def _send(self, op, payload):
        data = json.dumps(payload).encode()
        self.f.write(struct.pack("<II", op, len(data)) + data)
        self.f.flush()

    def _avail(self):
        n = W.DWORD()
        if not kernel32.PeekNamedPipe(self.h, None, 0, None, ctypes.byref(n), None):
            raise OSError("pipe closed")
        return n.value

    def _read(self, timeout=10.0):
        end = time.time() + timeout
        while time.time() < end:
            if self._avail() >= 8:
                op, ln = struct.unpack("<II", self.f.read(8))
                body = self.f.read(ln)
                return op, json.loads(body.decode("utf-8"))
            time.sleep(0.03)
        return None, None

    def cmd(self, cmd, args=None, evt=None, wait=False, timeout=10.0):
        nonce = str(uuid.uuid4())
        msg = {"cmd": cmd, "args": args or {}, "nonce": nonce}
        if evt:
            msg["evt"] = evt
        self._send(1, msg)
        if not wait:
            return None
        end = time.time() + timeout
        while time.time() < end:
            op, m = self._read(end - time.time())
            if m is None:
                break
            if m.get("nonce") == nonce:
                if m.get("evt") == "ERROR":
                    raise RuntimeError(m.get("data", {}).get("message", "Discord error"))
                return m.get("data")
            self._event(m)
        raise TimeoutError(cmd + " timed out")

    # --- oauth ---
    def _token_request(self, fields):
        cfg = config["discord"]
        base = {"client_id": cfg["client_id"], "client_secret": cfg.get("client_secret", "")}
        base.update(fields)
        req = urllib.request.Request("https://discord.com/api/oauth2/token",
                                     data=urllib.parse.urlencode(base).encode(),
                                     headers={"Content-Type": "application/x-www-form-urlencoded",
                                              "User-Agent": "pc-control-panel"})
        with urllib.request.urlopen(req, timeout=15) as r:
            tok = json.load(r)
        cfg.update(access_token=tok["access_token"], refresh_token=tok.get("refresh_token", ""),
                   expires_at=time.time() + int(tok.get("expires_in", 604800)) - 60)
        save_config(config)

    def _login(self):
        cfg = config["discord"]
        if cfg.get("access_token") and cfg.get("expires_at", 0) > time.time():
            try:
                self.cmd("AUTHENTICATE", {"access_token": cfg["access_token"]}, wait=True)
                return
            except Exception:
                pass
        if cfg.get("refresh_token"):
            try:
                self._token_request({"grant_type": "refresh_token", "refresh_token": cfg["refresh_token"]})
                self.cmd("AUTHENTICATE", {"access_token": cfg["access_token"]}, wait=True)
                return
            except Exception:
                pass
        with self.lock:
            self.status = {"status": "authorize", "message": "Click Authorize in the Discord popup on your PC"}
        data = self.cmd("AUTHORIZE", {"client_id": cfg["client_id"],
                                      "scopes": ["rpc", "rpc.voice.read", "rpc.voice.write", "identify"]},
                        wait=True, timeout=120)
        code = data["code"]
        try:
            self._token_request({"grant_type": "authorization_code", "code": code,
                                 "redirect_uri": cfg.get("redirect_uri") or "http://localhost"})
        except Exception:
            self._token_request({"grant_type": "authorization_code", "code": code})
        self.cmd("AUTHENTICATE", {"access_token": cfg["access_token"]}, wait=True)

    # --- voice state ---
    def _member(self, vs):
        u = vs.get("user", {})
        v = vs.get("voice_state", {})
        av = u.get("avatar")
        return {"id": u.get("id"), "name": vs.get("nick") or u.get("global_name") or u.get("username", "?"),
                "avatar": f"https://cdn.discordapp.com/avatars/{u.get('id')}/{av}.png?size=64" if av else None,
                "self_mute": bool(v.get("self_mute")), "self_deaf": bool(v.get("self_deaf")),
                "server_mute": bool(v.get("mute") or v.get("suppress")), "local_mute": bool(vs.get("mute")),
                "volume": vs.get("volume", 100)}

    def _load_channel(self):
        old = self.channel
        if old:
            for e in ("VOICE_STATE_CREATE", "VOICE_STATE_UPDATE", "VOICE_STATE_DELETE", "SPEAKING_START", "SPEAKING_STOP"):
                try:
                    self.cmd("UNSUBSCRIBE", {"channel_id": old["id"]}, evt=e)
                except Exception:
                    pass
        ch = self.cmd("GET_SELECTED_VOICE_CHANNEL", wait=True)
        with self.lock:
            self.speaking.clear()
            if not ch:
                self.channel, self.members = None, {}
                return
            self.channel = {"id": ch["id"], "name": ch.get("name", "Voice")}
            self.members = {m["id"]: m for m in (self._member(vs) for vs in ch.get("voice_states", []))}
        for e in ("VOICE_STATE_CREATE", "VOICE_STATE_UPDATE", "VOICE_STATE_DELETE", "SPEAKING_START", "SPEAKING_STOP"):
            self.cmd("SUBSCRIBE", {"channel_id": ch["id"]}, evt=e)

    def _event(self, m):
        evt, d = m.get("evt"), m.get("data") or {}
        with self.lock:
            if evt in ("VOICE_STATE_CREATE", "VOICE_STATE_UPDATE"):
                mm = self._member(d)
                self.members[mm["id"]] = mm
            elif evt == "VOICE_STATE_DELETE":
                self.members.pop(d.get("user", {}).get("id"), None)
            elif evt == "SPEAKING_START":
                self.speaking.add(d.get("user_id"))
            elif evt == "SPEAKING_STOP":
                self.speaking.discard(d.get("user_id"))
            elif evt == "VOICE_SETTINGS_UPDATE":
                self.me = {"mute": bool(d.get("mute")), "deaf": bool(d.get("deaf"))}
        if evt == "VOICE_CHANNEL_SELECT":
            self.pending["reload"] = True

    # --- main loop ---
    def run(self):
        while True:
            cfg = config["discord"]
            if not cfg.get("client_id"):
                with self.lock:
                    self.status = {"status": "setup", "message": "Add your Discord app id in Settings"}
                time.sleep(3)
                continue
            try:
                self._connect()
                self._send(0, {"v": 1, "client_id": cfg["client_id"]})
                op, ready = self._read(10)
                if not ready or ready.get("evt") != "READY":
                    raise OSError((ready or {}).get("message") or "Discord didn't answer")
                self._login()
                vs = self.cmd("GET_VOICE_SETTINGS", wait=True) or {}
                with self.lock:
                    self.me = {"mute": bool(vs.get("mute")), "deaf": bool(vs.get("deaf"))}
                self.cmd("SUBSCRIBE", evt="VOICE_SETTINGS_UPDATE")
                self.cmd("SUBSCRIBE", evt="VOICE_CHANNEL_SELECT")
                self._load_channel()
                with self.lock:
                    self.status = {"status": "ok", "message": ""}
                while config["discord"].get("client_id") == cfg["client_id"]:
                    while self.out:
                        c, a = self.out.pop(0)
                        self.cmd(c, a)
                    if self.pending.pop("reload", None):
                        self._load_channel()
                    if self._avail() >= 8:
                        op, m = self._read(2)
                        if op == 2:
                            raise OSError("Discord closed the connection")
                        if m:
                            self._event(m)
                    else:
                        time.sleep(0.05)
            except FileNotFoundError:
                with self.lock:
                    self.status = {"status": "closed", "message": "Discord isn't running on the PC"}
            except Exception as e:
                with self.lock:
                    self.status = {"status": "error", "message": str(e)[:200]}
                print("discord:", e)
            self._close()
            time.sleep(5)

    def _connect(self):
        import msvcrt
        last = None
        for i in range(10):
            try:
                self.f = open(rf"\\?\pipe\discord-ipc-{i}", "r+b", buffering=0)
                self.h = msvcrt.get_osfhandle(self.f.fileno())
                return
            except OSError as e:
                last = e
        raise FileNotFoundError(str(last))

    def _close(self):
        try:
            if self.f:
                self.f.close()
        except Exception:
            pass
        self.f = self.h = None
        with self.lock:
            self.channel, self.members = None, {}

    def action(self, what, user_id=None, value=None):
        if what == "mute":
            self.out.append(("SET_VOICE_SETTINGS", {"mute": not self.me["mute"]}))
        elif what == "deaf":
            self.out.append(("SET_VOICE_SETTINGS", {"deaf": not self.me["deaf"]}))
        elif what == "user_mute" and user_id:
            m = self.members.get(user_id, {})
            self.out.append(("SET_USER_VOICE_SETTINGS", {"user_id": user_id, "mute": not m.get("local_mute")}))
        elif what == "user_volume" and user_id:
            self.out.append(("SET_USER_VOICE_SETTINGS", {"user_id": user_id, "volume": int(min(max(float(value), 0), 200))}))
        else:
            return False
        return True


discord = DiscordRPC()

# =========================================================================== timers & alarms

alerts = []  # fired timers/alarms waiting for the tablet to show them


def _popup(text):
    def go():
        try:
            import winsound
            winsound.MessageBeep(0x40)
        except Exception:
            pass
        user32.MessageBoxW(None, text, "PC Control Panel", 0x40 | 0x40000 | 0x10000)
    threading.Thread(target=go, daemon=True).start()


def fire_alert(label, popup):
    alerts.append({"id": uuid.uuid4().hex[:10], "label": label, "at": time.time()})
    del alerts[:-10]
    if popup and IS_WIN:
        _popup(f"⏰ {label}")


def timers_loop():
    while True:
        time.sleep(1)
        try:
            now, changed = time.time(), False
            for t in list(config["timers"]):
                if t["ends_at"] <= now:
                    config["timers"].remove(t)
                    fire_alert(t.get("label") or "Timer done", t.get("popup", True))
                    changed = True
            lt = dt.datetime.now()
            hm, today = lt.strftime("%H:%M"), lt.date().isoformat()
            for a in config["alarms"]:
                if a.get("on") and a.get("time") == hm and a.get("last") != today and \
                        (not a.get("days") or lt.weekday() in a["days"]):
                    a["last"] = today
                    fire_alert(a.get("label") or f"Alarm {hm}", a.get("popup", True))
                    changed = True
            if changed:
                save_config(config)
        except Exception as e:
            print("timer error:", e)

# =========================================================================== network & ping

net_hist = {"down": [], "up": [], "ping": {}}
_dns = {}


def _resolve(host):
    ip, t = _dns.get(host, (None, 0))
    if not ip or time.time() - t > 300:
        ip = socket.gethostbyname(host)
        _dns[host] = (ip, time.time())
    return ip


def tcp_ping(host, port):
    try:
        ip = _resolve(host)
        t0 = time.perf_counter()
        with socket.create_connection((ip, int(port)), timeout=2):
            pass
        return round((time.perf_counter() - t0) * 1000, 1)
    except Exception:
        return None


def net_loop():
    last = psutil.net_io_counters()
    lt = time.time()
    tick = 0
    while True:
        time.sleep(1)
        try:
            cur, now = psutil.net_io_counters(), time.time()
            dt_ = max(now - lt, 0.001)
            down = (cur.bytes_recv - last.bytes_recv) / dt_
            up = (cur.bytes_sent - last.bytes_sent) / dt_
            last, lt = cur, now
            for k, v in (("down", down), ("up", up)):
                net_hist[k] = (net_hist[k] + [round(v)])[-60:]
            if tick % 2 == 0:
                for name, host, port in config["ping_targets"][:8]:
                    ms = tcp_ping(host, port)
                    net_hist["ping"][name] = (net_hist["ping"].get(name, []) + [ms])[-30:]
                for k in list(net_hist["ping"]):
                    if k not in [t[0] for t in config["ping_targets"]]:
                        del net_hist["ping"][k]
            tick += 1
            pings = {k: v[-1] for k, v in net_hist["ping"].items() if v}
            ok = [v for v in pings.values() if v is not None]
            with lock:
                state["net"] = {"down": round(down), "up": round(up), "ping": min(ok) if ok else None}
        except Exception as e:
            print("net error:", e)

# =========================================================================== auto-start

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "PCControlPanel"


def autostart_get():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_NAME)
            return True
    except Exception:
        return False


def autostart_set(on):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            exe = Path(sys.executable)
            pyw = exe.with_name("pythonw.exe")
            exe = pyw if pyw.exists() else exe
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, f'"{exe}" "{Path(__file__).resolve()}"')
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
            except FileNotFoundError:
                pass


def public_settings():
    return {"weather": config.get("weather"), "theme": config.get("theme", "rgb"),
            "clock24": config.get("clock24", True), "rgb_anim": config.get("rgb_anim", True),
            "autostart": autostart_get() if IS_WIN else False,
            "discord_app": bool(config["discord"].get("client_id")),
            "ping_targets": config["ping_targets"]}

# =========================================================================== soundboard

SOUND_DIR = HERE / "sounds"
SOUND_EXT = {".mp3", ".wav", ".wma", ".m4a"}


def _write_wav(path, samples, rate=22050):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, x)) * 30000)) for x in samples))


def _tone(freqs, dur, rate=22050, shape="sine", vol=0.5, slide=0.0, decay=0.0):
    out = []
    n = int(dur * rate)
    ph = [0.0] * len(freqs)
    for i in range(n):
        t = i / rate
        env = min(1, i / (rate * 0.01)) * min(1, (n - i) / (rate * 0.03)) * (math.exp(-decay * t) if decay else 1)
        v = 0.0
        for k, f in enumerate(freqs):
            ph[k] += (f * (1 + slide * t / dur)) / rate
            x = ph[k] % 1.0
            v += (math.sin(2 * math.pi * x) if shape == "sine" else (2 * x - 1) if shape == "saw" else (1 if x < .5 else -1))
        out.append(vol * env * v / len(freqs))
    return out


def make_starter_sounds():
    """Create a few fun sounds the first time, so the soundboard isn't empty."""
    if SOUND_DIR.exists() and any(SOUND_DIR.iterdir()):
        return
    SOUND_DIR.mkdir(exist_ok=True)
    import random
    rnd = random.Random(7)
    _write_wav(SOUND_DIR / "Airhorn.wav", _tone([466, 587, 698], 0.35, shape="saw", vol=.6) + [0.0] * 1500 +
               _tone([466, 587, 698], 0.9, shape="saw", vol=.6))
    _write_wav(SOUND_DIR / "Sad trombone.wav", sum((_tone([f], d, shape="saw", vol=.4, slide=-.04)
                                                    for f, d in ((294, .45), (277, .45), (262, .45), (247, 1.3))), []))
    roll = [rnd.uniform(-1, 1) * .5 * (0.4 + 0.6 * ((i // 900) % 2)) for i in range(int(22050 * 1.6))]
    _write_wav(SOUND_DIR / "Drumroll.wav", roll + _tone([110], .5, vol=.8, decay=6))
    _write_wav(SOUND_DIR / "Ding.wav", _tone([1318, 2637], 1.2, vol=.5, decay=4))
    _write_wav(SOUND_DIR / "Laser.wav", _tone([1800], .35, shape="square", vol=.3, slide=-.85))
    _write_wav(SOUND_DIR / "Victory.wav", sum((_tone([f, f * 1.25], d, shape="square", vol=.25)
                                               for f, d in ((523, .14), (523, .14), (523, .14), (523, .45), (415, .45),
                                                            (466, .45), (523, .25), (466, .12), (523, 1.0))), []))


def list_sounds():
    if not SOUND_DIR.exists():
        return []
    out = []
    for f in sorted(SOUND_DIR.iterdir(), key=lambda f: f.name.lower()):
        if f.is_file() and f.suffix.lower() in SOUND_EXT:
            out.append({"name": f.stem, "file": f.name, "volume": config["sound_volume"].get(f.name, 80)})
    return out


def sound_file(name):
    for f in (SOUND_DIR.iterdir() if SOUND_DIR.exists() else []):
        if f.suffix.lower() in SOUND_EXT and (f.name == name or f.stem == name):
            return f
    return None


_snd_q = collections.deque()
_snd_ev = threading.Event()


def _mci(cmd):
    buf = ctypes.create_unicode_buffer(256)
    ctypes.windll.winmm.mciSendStringW(cmd, buf, 255, None)
    return buf.value


def sound_loop():
    """All MCI calls happen on this one thread."""
    playing = {}
    n = 0
    while True:
        _snd_ev.wait(0.5)
        _snd_ev.clear()
        while _snd_q:
            what, arg = _snd_q.popleft()
            try:
                if what == "play":
                    f, vol = arg
                    n += 1
                    alias = f"pcp{n}"
                    _mci(f'open "{f}" type mpegvideo alias {alias}')
                    _mci(f"setaudio {alias} volume to {int(vol * 10)}")
                    _mci(f"play {alias}")
                    playing[alias] = time.time()
                elif what == "stop":
                    for a in list(playing):
                        _mci(f"close {a}")
                    playing.clear()
            except Exception as e:
                print("sound error:", e)
        for a in list(playing):
            if time.time() - playing[a] > 1 and _mci(f"status {a} mode") != "playing":
                _mci(f"close {a}")
                playing.pop(a, None)


def play_sound(name):
    f = sound_file(name)
    if not f:
        return False
    _snd_q.append(("play", (str(f), config["sound_volume"].get(f.name, 80))))
    _snd_ev.set()
    return True


def stop_sounds():
    _snd_q.append(("stop", None))
    _snd_ev.set()

# =========================================================================== monitor brightness + warm screen

if IS_WIN:
    class PHYSICAL_MONITOR(ctypes.Structure):
        _fields_ = [("hPhysicalMonitor", H), ("szPhysicalMonitorDescription", W.WCHAR * 128)]

    class MONITORINFOEXW(ctypes.Structure):
        _fields_ = [("cbSize", W.DWORD), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", W.DWORD),
                    ("szDevice", W.WCHAR * 32)]

disp_pool = ThreadPoolExecutor(max_workers=1)


def _hmonitors():
    out = []

    def cb(hmon, _hdc, _rect, _lp):
        mi = MONITORINFOEXW()
        mi.cbSize = ctypes.sizeof(MONITORINFOEXW)
        user32.GetMonitorInfoW(hmon, ctypes.cast(ctypes.byref(mi), ctypes.POINTER(MONITORINFO)))
        out.append((hmon, mi.szDevice, bool(mi.dwFlags & 1), mi.rcMonitor.left))
        return True

    user32.EnumDisplayMonitors(None, None, MonitorEnumProc(cb), 0)
    out.sort(key=lambda m: (not m[2], m[3]))
    return out


def _with_physical(hmon, fn):
    dx = ctypes.WinDLL("dxva2")
    n = W.DWORD()
    if not dx.GetNumberOfPhysicalMonitorsFromHMONITOR(H(hmon), ctypes.byref(n)) or not n.value:
        return None
    arr = (PHYSICAL_MONITOR * n.value)()
    if not dx.GetPhysicalMonitorsFromHMONITOR(H(hmon), n.value, arr):
        return None
    try:
        return fn(dx, arr[0])
    finally:
        dx.DestroyPhysicalMonitors(n.value, arr)


def _displays_read():
    res = []
    for i, (hmon, dev, primary, _x) in enumerate(_hmonitors()):
        def rd(dx, pm):
            mn, cur, mx = W.DWORD(), W.DWORD(), W.DWORD()
            ok = dx.GetMonitorBrightness(H(pm.hPhysicalMonitor), ctypes.byref(mn), ctypes.byref(cur), ctypes.byref(mx))
            return {"name": pm.szPhysicalMonitorDescription or f"Screen {i + 1}",
                    "brightness": round(100 * (cur.value - mn.value) / max(mx.value - mn.value, 1)) if ok else None}
        info = None
        try:
            info = _with_physical(hmon, rd)
        except Exception:
            pass
        info = info or {"name": f"Screen {i + 1}", "brightness": None}
        info.update(i=i, primary=primary)
        res.append(info)
    return res


def _display_set(i, level):
    mons = _hmonitors()
    hmon = mons[min(max(int(i), 0), len(mons) - 1)][0]

    def wr(dx, pm):
        mn, cur, mx = W.DWORD(), W.DWORD(), W.DWORD()
        dx.GetMonitorBrightness(H(pm.hPhysicalMonitor), ctypes.byref(mn), ctypes.byref(cur), ctypes.byref(mx))
        val = mn.value + round((mx.value - mn.value) * min(max(float(level), 0), 100) / 100)
        return bool(dx.SetMonitorBrightness(H(pm.hPhysicalMonitor), val))
    return bool(_with_physical(hmon, wr))


def set_warm(level):
    """Warm-screen filter (like night light) using each screen's gamma ramp. 0 = off."""
    k = min(max(float(level), 0), 100) / 100
    gains = (1.0, 1 - 0.22 * k, 1 - 0.5 * k)  # red, green, blue
    ramp = (W.WORD * 768)()
    for c, gmul in enumerate(gains):
        for i in range(256):
            ramp[c * 256 + i] = min(65535, int(i * 257 * gmul))
    ok = False
    for _hmon, dev, _p, _x in _hmonitors():
        hdc = gdi32.CreateDCW(None, dev, None, None)
        if hdc:
            ok = bool(gdi32.SetDeviceGammaRamp(H(hdc), ctypes.byref(ramp))) or ok
            gdi32.DeleteDC(H(hdc))
    return ok

# =========================================================================== game mode

def _active_scheme():
    out = subprocess.run(["powercfg", "/getactivescheme"], capture_output=True, text=True,
                         creationflags=CREATE_NO_WINDOW)
    m = re.search(r"[0-9a-fA-F-]{36}", out.stdout)
    return m.group(0) if m else None


def _system_sounds_mute(on):
    def go():
        for sess in AudioUtilities.GetAllSessions():
            try:
                if sess.Process is None:  # the "System sounds" session
                    sess.SimpleAudioVolume.SetMute(1 if on else 0, None)
            except Exception:
                pass
        return True
    return bool(audio_call(go))


def game_mode(on):
    gm, report = config["gamemode"], []
    if on and not gm.get("on"):
        gm["prev_scheme"] = _active_scheme()
        r = subprocess.run(["powercfg", "/setactive", "SCHEME_MIN"], capture_output=True,
                           creationflags=CREATE_NO_WINDOW)
        report.append("High performance power plan" if r.returncode == 0 else "Power plan unchanged (not available)")
        closed = 0
        targets = {n.lower() for n in config["gamemode_close"]}
        for w in list_windows():
            if w["process"].lower() in targets:
                user32.PostMessageW(H(w["hwnd"]), 0x0010, 0, 0)
                closed += 1
        report.append(f"Closed {closed} app window{'s' if closed != 1 else ''}")
        report.append("Notification sounds muted" if _system_sounds_mute(True) else "Couldn't mute notification sounds")
        gm.update(on=True, since=time.time(), report=report)
    elif not on and gm.get("on"):
        if gm.get("prev_scheme"):
            subprocess.run(["powercfg", "/setactive", gm["prev_scheme"]], capture_output=True,
                           creationflags=CREATE_NO_WINDOW)
        _system_sounds_mute(False)
        gm.update(on=False, report=["Power plan and sounds restored"])
    save_config(config)
    return gm

# =========================================================================== notes & to-do

NOTES_FILE = HERE / "notes.json"


def load_notes():
    try:
        return json.loads(NOTES_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"notes": [{"id": "n1", "title": "Quick note", "text": "", "t": time.time()}], "todo": []}


def save_notes(data):
    notes = [{"id": str(n.get("id"))[:20], "title": str(n.get("title", ""))[:120], "text": str(n.get("text", ""))[:50000],
              "t": float(n.get("t") or time.time())} for n in (data.get("notes") or [])[:100]]
    todo = [{"id": str(x.get("id"))[:20], "text": str(x.get("text", ""))[:300], "done": bool(x.get("done"))}
            for x in (data.get("todo") or [])[:300]]
    NOTES_FILE.write_text(json.dumps({"notes": notes, "todo": todo}, ensure_ascii=False, indent=1), encoding="utf-8")

# =========================================================================== free games & deals

_deals_cache = {}


def _get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 pc-control-panel"})
    with urllib.request.urlopen(req, timeout=12) as r:
        return json.load(r)


def _epic_img(el):
    imgs = {i.get("type"): i.get("url") for i in el.get("keyImages") or []}
    return imgs.get("OfferImageWide") or imgs.get("DieselStoreFrontWide") or imgs.get("Thumbnail") or next(iter(imgs.values()), None)


def epic_free(cc):
    data = _get_json(f"https://store-site-backend-static.ak.epicgames.com/freeGamesPromotions?locale=en-US&country={cc}&allowCountries={cc}")
    now, upcoming = [], []
    for el in data["data"]["Catalog"]["searchStore"]["elements"]:
        promos = el.get("promotions") or {}
        slug = el.get("productSlug") or next((m.get("pageSlug") for m in (el.get("catalogNs") or {}).get("mappings") or []), None) \
            or next((m.get("pageSlug") for m in el.get("offerMappings") or []), None)
        url = f"https://store.epicgames.com/p/{slug}" if slug else "https://store.epicgames.com/free-games"
        item = {"title": el.get("title"), "img": _epic_img(el), "url": url, "store": "Epic"}
        cur = [o for grp in promos.get("promotionalOffers") or [] for o in grp.get("promotionalOffers") or []]
        nxt = [o for grp in promos.get("upcomingPromotionalOffers") or [] for o in grp.get("promotionalOffers") or []]
        price = ((el.get("price") or {}).get("totalPrice") or {}).get("discountPrice", 1)
        if cur and price == 0:
            now.append(dict(item, until=cur[0].get("endDate")))
        elif nxt and any((o.get("discountSetting") or {}).get("discountPercentage") == 0 for o in nxt):
            upcoming.append(dict(item, starts=nxt[0].get("startDate")))
    return now, upcoming


def giveaways():
    data = _get_json("https://www.gamerpower.com/api/filter?platform=steam.epic-games-store.gog&type=game&sort-by=popularity")
    out = []
    for g in data[:12] if isinstance(data, list) else []:
        out.append({"title": g.get("title"), "img": g.get("thumbnail"), "url": g.get("open_giveaway_url") or g.get("gamerpower_url"),
                    "store": g.get("platforms", ""), "worth": g.get("worth"), "until": g.get("end_date")})
    return out


def steam_deals(cc):
    data = _get_json(f"https://store.steampowered.com/api/featuredcategories?cc={cc}&l=english")
    out = []
    for it in ((data.get("specials") or {}).get("items") or [])[:16]:
        out.append({"title": it.get("name"), "img": it.get("header_image") or it.get("large_capsule_image"),
                    "url": f"https://store.steampowered.com/app/{it.get('id')}", "store": "Steam",
                    "discount": it.get("discount_percent"), "price": it.get("final_price"),
                    "orig": it.get("original_price"), "currency": it.get("currency")})
    return out


def deals(cc):
    cc = re.sub(r"[^A-Z]", "", str(cc).upper())[:2] or "US"
    hit = _deals_cache.get(cc)
    if hit and time.time() - hit["t"] < 3600:
        return hit["data"]
    res = {"epic_now": [], "epic_next": [], "giveaways": [], "steam": [], "errors": []}
    for key, fn in (("epic", lambda: epic_free(cc)), ("giveaways", giveaways), ("steam", lambda: steam_deals(cc))):
        try:
            v = fn()
            if key == "epic":
                res["epic_now"], res["epic_next"] = v
            else:
                res[key] = v
        except Exception as e:
            res["errors"].append(f"{key}: {e}")
    _deals_cache[cc] = {"t": time.time(), "data": res}
    return res

# =========================================================================== Fortnite item shop

_fn_cache = {"t": 0, "data": None}


def _hexcol(c):
    c = (c or "")[:6]
    return "#" + c if re.fullmatch(r"[0-9a-fA-F]{6}", c) else None


def fortnite_shop():
    if _fn_cache["data"] and time.time() - _fn_cache["t"] < 1800:
        return _fn_cache["data"]
    raw = _get_json("https://fortnite-api.com/v2/shop")["data"]
    items = []
    for e in raw.get("entries") or []:
        br, tracks, cars = e.get("brItems") or [], e.get("tracks") or [], e.get("cars") or []
        instr, lego = e.get("instruments") or [], e.get("legoKits") or []
        first = (br or cars or instr or lego or [{}])[0]
        bundle = e.get("bundle") or {}
        if bundle:
            name, kind = bundle.get("name"), "Bundle"
        elif br or cars or instr or lego:
            name, kind = first.get("name"), (first.get("type") or {}).get("displayValue") or "Item"
        elif tracks:
            name, kind = f"{tracks[0].get('title')} – {tracks[0].get('artist')}", "Jam Track"
        else:
            continue
        renders = (e.get("newDisplayAsset") or {}).get("renderImages") or []
        imgs = first.get("images") or {}
        img = (renders[0].get("image") if renders else None) or bundle.get("image") or imgs.get("featured") \
            or imgs.get("icon") or imgs.get("large") or imgs.get("small") or (tracks[0].get("albumArt") if tracks else None)
        cols = e.get("colors") or {}
        items.append({"id": e.get("offerId"), "name": name or "?", "kind": kind,
                      "rarity": (first.get("rarity") or {}).get("displayValue") or "",
                      "img": img, "price": e.get("finalPrice"), "regular": e.get("regularPrice"),
                      "section": ((e.get("layout") or {}).get("name") or "Other").strip(),
                      "out": e.get("outDate"), "count": len(br) + len(cars) + len(instr) + len(lego) + len(tracks),
                      "c1": _hexcol(cols.get("color1")), "c2": _hexcol(cols.get("color3") or cols.get("color2")),
                      "sort": e.get("sortPriority") or 0})
    items.sort(key=lambda x: (x["kind"] == "Jam Track", x["section"].lower(), -x["sort"]))
    data = {"date": raw.get("date"), "vbuck": raw.get("vbuckIcon"), "items": items}
    _fn_cache.update(t=time.time(), data=data)
    return data

# =========================================================================== AI chat (Ollama)

def ollama_models():
    try:
        d = _get_json(config["ollama_url"].rstrip("/") + "/api/tags")
        return {"ok": True, "models": [m.get("name") for m in d.get("models") or []]}
    except Exception as e:
        return {"ok": False, "error": str(e), "models": []}

# =========================================================================== clipboard history

CLIP_HIST = collections.deque(maxlen=25)  # memory only - never written to disk
clip_paused = [False]


def cliphist_loop():
    user32.GetClipboardSequenceNumber.restype = W.DWORD
    last_seq = None
    while True:
        time.sleep(0.8)
        try:
            seq = user32.GetClipboardSequenceNumber()
            if seq == last_seq:
                continue
            last_seq = seq
            if clip_paused[0]:
                continue
            txt = clip_get()
            if not txt or not txt.strip() or len(txt) > 20000:
                continue
            for i, c in enumerate(CLIP_HIST):
                if c["text"] == txt:
                    del CLIP_HIST[i]
                    break
            CLIP_HIST.appendleft({"id": uuid.uuid4().hex[:8], "text": txt, "t": time.time()})
        except Exception as e:
            print("clipboard history error:", e)

# =========================================================================== web server

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    # ---- minimal WebSocket for the touchpad (smooth, low-latency) ----
    def _websocket(self):
        key = self.headers.get("Sec-WebSocket-Key", "")
        accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        self.send_response(101, "Switching Protocols")
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept)
        self.end_headers()
        self.wfile.flush()
        self.close_connection = True
        rf = self.rfile
        while True:
            head = rf.read(2)
            if len(head) < 2:
                return
            op, ln = head[0] & 0x0F, head[1] & 0x7F
            if ln == 126:
                ln = struct.unpack(">H", rf.read(2))[0]
            elif ln == 127:
                ln = struct.unpack(">Q", rf.read(8))[0]
            mask = rf.read(4) if head[1] & 0x80 else b"\0\0\0\0"
            data = bytes(b ^ mask[i % 4] for i, b in enumerate(rf.read(ln)))
            if op == 8:
                return
            if op == 9:
                self.wfile.write(bytes([0x8A, len(data)]) + data)
                self.wfile.flush()
                continue
            if op == 1:
                try:
                    handle_input(json.loads(data.decode("utf-8")))
                except Exception as e:
                    print("input error:", e)

    def _ai_chat(self, body):
        msgs = [{"role": m.get("role") if m.get("role") in ("user", "assistant", "system") else "user",
                 "content": str(m.get("content", ""))[:20000]} for m in (body.get("messages") or [])[-40:]]
        payload = json.dumps({"model": str(body.get("model", "")), "messages": msgs, "stream": True}).encode()
        req = urllib.request.Request(config["ollama_url"].rstrip("/") + "/api/chat", data=payload,
                                     headers={"Content-Type": "application/json"})
        try:
            upstream = urllib.request.urlopen(req, timeout=300)
        except Exception as e:
            return self._send(502, {"error": f"Couldn't reach Ollama: {e}"})
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            for line in upstream:
                if line.strip():
                    self.wfile.write(line if line.endswith(b"\n") else line + b"\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass  # tablet pressed Stop
        finally:
            upstream.close()

    def _live(self, q):
        mons = list_monitors()
        m = mons[min(max(int((q.get("m") or ["0"])[0]), 0), len(mons) - 1)]
        width = min(max(int((q.get("w") or ["1280"])[0]), 320), 2560)
        quality = min(max(int((q.get("q") or ["60"])[0]), 20), 95)
        fps = min(max(float((q.get("fps") or ["10"])[0]), 1), 30)
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            while True:
                t0 = time.time()
                data, mime = capture_frame(m, width, quality)
                self.wfile.write(b"--frame\r\nContent-Type: " + mime.encode() +
                                 b"\r\nContent-Length: " + str(len(data)).encode() + b"\r\n\r\n" + data + b"\r\n")
                self.wfile.flush()
                time.sleep(max(0.0, 1.0 / fps - (time.time() - t0)))
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            return

    def _send_file(self, f, inline):
        size = f.stat().st_size
        ctype = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
                 ".webp": "image/webp", ".bmp": "image/bmp"}.get(f.suffix.lower(), "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size))
        disp = "inline" if inline else "attachment"
        self.send_header("Content-Disposition", f"{disp}; filename*=UTF-8''{quote(f.name)}")
        self.end_headers()
        with open(f, "rb") as fh:
            shutil.copyfileobj(fh, self.wfile, 1024 * 256)

    def _remote(self):
        return is_remote(self.client_address[0])

    def _blocked(self):
        if self._remote():  # only devices on the home network may use it
            self.close_connection = True
            self._send(403, b"PC Control Panel only works on your home network.", "text/plain; charset=utf-8")
            return True
        return False

    def _send(self, code, body, ctype="application/json", cache=False):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:
            return {}

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        p = u.path
        if self._blocked():
            return
        try:
            if p in ("/", "/index.html"):
                return self._send(200, (HERE / "dashboard.html").read_bytes(), "text/html; charset=utf-8")
            if p == "/api/state":
                with lock:
                    s = dict(state)
                s["power"] = power_state()
                s["features"] = {"audio": HAVE_AUDIO}
                s["alerts"] = alerts[-5:]
                s["discord"] = discord.snapshot()
                s["timers"] = [dict(t, left=max(0, round(t["ends_at"] - time.time()))) for t in config["timers"]]
                self._send(200, s)
            elif p == "/api/apps":
                self._send(200, scan_apps())
            elif p == "/api/windows":
                self._send(200, list_windows())
            elif p == "/api/audio":
                self._send(200, audio_call(_audio_read) or {"unavailable": True})
            elif p == "/api/icon":
                data = icon_png((q.get("id") or [""])[0])
                if data:
                    self._send(200, data, "image/png", cache=True)
                else:
                    self._send(404, b"", "text/plain")
            elif p == "/ws":
                self._websocket()
            elif p == "/api/files":
                self._send(200, {"folder": str(share_dir()), "files": list_files()})
            elif p.startswith("/api/files/"):
                f = safe_file(unquote(p[len("/api/files/"):]))
                if f:
                    self._send_file(f, inline="inline" in q)
                else:
                    self._send(404, {"error": "no such file"})
            elif p == "/api/clipboard":
                self._send(200, {"text": clip_get()})
            elif p == "/api/deck":
                self._send(200, config["deck"])
            elif p == "/api/monitors":
                self._send(200, list_monitors())
            elif p == "/api/live.mjpg":
                self._live(q)
            elif p == "/api/playtime":
                self._send(200, playtime_report())
            elif p == "/api/settings":
                self._send(200, public_settings())
            elif p == "/api/sounds":
                self._send(200, list_sounds())
            elif p == "/api/displays":
                self._send(200, {"displays": disp_pool.submit(_displays_read).result(timeout=15) if IS_WIN else [],
                                 "warm": config.get("warm", 0)})
            elif p == "/api/gamemode":
                self._send(200, {"gamemode": config["gamemode"], "close": config["gamemode_close"],
                                 "running": sorted({w["process"] for w in list_windows() if not w["protected"]},
                                                   key=str.lower) if IS_WIN else []})
            elif p == "/api/notes":
                self._send(200, load_notes())
            elif p == "/api/history":
                self._send(200, list(HISTORY))
            elif p == "/api/deals":
                self._send(200, deals((q.get("cc") or ["US"])[0]))
            elif p == "/api/fortnite":
                self._send(200, fortnite_shop())
            elif p == "/api/ai/models":
                self._send(200, dict(ollama_models(), url=config["ollama_url"]))
            elif p == "/api/cliphist":
                self._send(200, {"items": list(CLIP_HIST), "paused": clip_paused[0]})
            elif p == "/api/steam":
                self._send(200, steam_games() if IS_WIN else [])
            elif p == "/api/alarms":
                self._send(200, {"alarms": config["alarms"], "timers": config["timers"]})
            elif p == "/api/net":
                self._send(200, {"down": net_hist["down"], "up": net_hist["up"], "ping": net_hist["ping"],
                                 "targets": config["ping_targets"]})
            elif p == "/api/screenshot.png":
                if last_shot["png"]:
                    self._send(200, last_shot["png"], "image/png")
                else:
                    self._send(404, b"", "text/plain")
            else:
                self._send(404, {"error": "not found"})
        except Exception as e:
            print("GET error", p, e)
            self._send(500, {"error": str(e)})

    def do_POST(self):
        u = urlparse(self.path)
        p = u.path
        if self._blocked():
            return
        if p == "/api/upload":
            return self._upload(parse_qs(u.query))
        if p == "/api/ai/chat":
            return self._ai_chat(self._json())
        if p == "/api/sounds/upload":
            return self._upload(parse_qs(u.query), to_sounds=True)
        body = self._json()
        try:
            if p.startswith("/api/media/"):
                cmd = p.rsplit("/", 1)[1]
                if cmd not in VK:
                    return self._send(400, {"ok": False})
                media_cmd(cmd)
                self._send(200, {"ok": True})
            elif p == "/api/launch":
                self._send(200, {"ok": launch_app(body.get("id", ""))})
            elif p == "/api/apps/flag":
                name, flag, on = body.get("name"), body.get("flag"), bool(body.get("on"))
                if flag not in ("pinned", "hidden") or not name:
                    return self._send(400, {"ok": False})
                lst = config[flag]
                if on and name not in lst:
                    lst.append(name)
                if not on and name in lst:
                    lst.remove(name)
                save_config(config)
                self._send(200, {"ok": True})
            elif p.startswith("/api/power/"):
                self._send(200, {"ok": power(p.rsplit("/", 1)[1])})
            elif p == "/api/window/close":
                ok, msg = close_window(int(body.get("hwnd", 0)), int(body.get("pid", 0)), bool(body.get("force")))
                self._send(200, {"ok": ok, "message": msg})
            elif p == "/api/audio/set":
                ok = audio_call(_audio_set, body.get("target"), body.get("level"), body.get("muted"))
                self._send(200, {"ok": bool(ok)})
            elif p == "/api/deck":
                try:
                    save_deck(body.get("items", []))
                    self._send(200, {"ok": True})
                except ValueError as e:
                    self._send(200, {"ok": False, "message": str(e)})
            elif p == "/api/deck/run":
                try:
                    ok, msg = run_deck(body.get("id"))
                except ValueError as e:
                    ok, msg = False, str(e)
                self._send(200, {"ok": ok, "message": msg})
            elif p == "/api/live/click":
                click_at(body.get("m", 0), body.get("x", 0), body.get("y", 0),
                         body.get("button", "left"), bool(body.get("double")))
                self._send(200, {"ok": True})
            elif p == "/api/playtime/settings":
                config["break_minutes"] = max(0, min(600, int(body.get("break_minutes", 0))))
                save_config(config)
                self._send(200, {"ok": True})
            elif p == "/api/settings":
                if "weather" in body:
                    w = body["weather"]
                    if not (w is None or (isinstance(w, dict) and {"name", "lat", "lon"} <= set(w))):
                        return self._send(400, {"ok": False})
                    config["weather"] = None if w is None else {"name": str(w["name"])[:80],
                                                                "lat": float(w["lat"]), "lon": float(w["lon"])}
                if body.get("theme") in ("rgb", "red", "blue", "purple", "green", "gold", "mono"):
                    config["theme"] = body["theme"]
                for k in ("clock24", "rgb_anim"):
                    if k in body:
                        config[k] = bool(body[k])
                if "ping_targets" in body:
                    tg = []
                    for t in body["ping_targets"][:8]:
                        name, host, port = str(t[0])[:30], str(t[1]).strip()[:120], int(t[2] if len(t) > 2 else 443)
                        if name and re.match(r"^[A-Za-z0-9.\-]+$", host) and 0 < port < 65536:
                            tg.append([name, host, port])
                    config["ping_targets"] = tg
                save_config(config)
                self._send(200, {"ok": True})
            elif p == "/api/sounds/play":
                self._send(200, {"ok": play_sound(str(body.get("name", "")))})
            elif p == "/api/sounds/stop":
                stop_sounds()
                self._send(200, {"ok": True})
            elif p == "/api/sounds/volume":
                f = sound_file(str(body.get("name", "")))
                if f:
                    config["sound_volume"][f.name] = int(min(max(float(body.get("volume", 80)), 0), 100))
                    save_config(config)
                self._send(200, {"ok": bool(f)})
            elif p == "/api/sounds/delete":
                f = sound_file(str(body.get("name", "")))
                if f:
                    f.unlink()
                self._send(200, {"ok": bool(f)})
            elif p == "/api/displays/brightness":
                ok = disp_pool.submit(_display_set, body.get("i", 0), body.get("level", 50)).result(timeout=15)
                self._send(200, {"ok": ok})
            elif p == "/api/displays/warm":
                config["warm"] = int(min(max(float(body.get("level", 0)), 0), 100))
                save_config(config)
                self._send(200, {"ok": disp_pool.submit(set_warm, config["warm"]).result(timeout=15)})
            elif p == "/api/gamemode":
                if "close" in body:
                    config["gamemode_close"] = [str(x)[:80] for x in body["close"]][:40]
                    save_config(config)
                gm = game_mode(bool(body["on"])) if "on" in body else config["gamemode"]
                self._send(200, {"ok": True, "gamemode": gm})
            elif p == "/api/notes":
                save_notes(body)
                self._send(200, {"ok": True})
            elif p == "/api/cliphist/copy":
                item = next((c for c in CLIP_HIST if c["id"] == body.get("id")), None)
                self._send(200, {"ok": bool(item) and clip_set(item["text"])})
            elif p == "/api/cliphist/clear":
                CLIP_HIST.clear()
                self._send(200, {"ok": True})
            elif p == "/api/cliphist/pause":
                clip_paused[0] = bool(body.get("on"))
                self._send(200, {"ok": True, "paused": clip_paused[0]})
            elif p == "/api/ai/settings":
                url = str(body.get("url", "")).strip().rstrip("/")
                if not re.match(r"^https?://[A-Za-z0-9.\-]+(:\d+)?$", url):
                    return self._send(400, {"ok": False, "message": "Use something like http://localhost:11434"})
                config["ollama_url"] = url
                save_config(config)
                self._send(200, {"ok": True})
            elif p == "/api/autostart":
                autostart_set(bool(body.get("on")))
                self._send(200, {"ok": True, "on": autostart_get()})
            elif p == "/api/quit":
                self._send(200, {"ok": True})
                threading.Timer(0.5, lambda: os._exit(0)).start()
            elif p == "/api/steam/launch":
                aid = str(body.get("appid", ""))
                if not aid.isdigit():
                    return self._send(400, {"ok": False})
                os.startfile(f"steam://rungameid/{aid}")
                self._send(200, {"ok": True})
            elif p == "/api/timer":
                secs = max(1, min(int(body.get("seconds", 60)), 24 * 3600))
                config["timers"].append({"id": uuid.uuid4().hex[:8], "label": str(body.get("label", ""))[:60],
                                         "ends_at": time.time() + secs, "total": secs,
                                         "popup": bool(body.get("popup", True))})
                save_config(config)
                self._send(200, {"ok": True})
            elif p == "/api/timer/cancel":
                config["timers"] = [t for t in config["timers"] if t["id"] != body.get("id")]
                save_config(config)
                self._send(200, {"ok": True})
            elif p == "/api/alarms":
                al = []
                for a in (body.get("alarms") or [])[:30]:
                    if not re.fullmatch(r"\d\d:\d\d", str(a.get("time", ""))):
                        continue
                    al.append({"id": str(a.get("id") or uuid.uuid4().hex[:8])[:20], "time": a["time"],
                               "label": str(a.get("label", ""))[:60], "on": bool(a.get("on", True)),
                               "popup": bool(a.get("popup", True)), "last": a.get("last"),
                               "days": [int(d) for d in (a.get("days") or []) if 0 <= int(d) <= 6]})
                config["alarms"] = al
                save_config(config)
                self._send(200, {"ok": True})
            elif p == "/api/alerts/dismiss":
                alerts[:] = [a for a in alerts if a["id"] != body.get("id")]
                self._send(200, {"ok": True})
            elif p == "/api/discord":
                if "client_id" in body:
                    cid = str(body.get("client_id", "")).strip()
                    if cid and not cid.isdigit():
                        return self._send(400, {"ok": False, "message": "The app id is a long number"})
                    config["discord"] = {"client_id": cid, "client_secret": str(body.get("client_secret", "")).strip(),
                                         "redirect_uri": "http://localhost"} if cid else {}
                    save_config(config)
                    return self._send(200, {"ok": True})
                ok = discord.action(body.get("action"), body.get("user_id"), body.get("value"))
                self._send(200, {"ok": ok})
            elif p == "/api/input":
                handle_input(body)
                self._send(200, {"ok": True})
            elif p == "/api/clipboard":
                self._send(200, {"ok": clip_set(str(body.get("text", ""))[:200000])})
            elif p == "/api/open-url":
                url = str(body.get("url", "")).strip()
                if not re.match(r"^https?://", url, re.I):
                    return self._send(400, {"ok": False, "message": "Only http/https links"})
                os.startfile(url)
                self._send(200, {"ok": True})
            elif p == "/api/files/reveal":
                f = safe_file(body.get("name"))
                if f:
                    subprocess.Popen(["explorer", "/select,", str(f)])
                else:
                    subprocess.Popen(["explorer", str(share_dir())])
                self._send(200, {"ok": True})
            elif p == "/api/screenshot":
                self._send(200, {"ok": True, "file": take_screenshot()})
            else:
                self._send(404, {"error": "not found"})
        except Exception as e:
            print("POST error", p, e)
            self._send(500, {"ok": False, "message": str(e)})


class Server(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # Windows: no second copy on the same port
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def _upload(self, q, to_sounds=False):
    n = int(self.headers.get("Content-Length") or 0)
    if n <= 0 or n > 4 * 1024 ** 3:
        self.close_connection = True
        return self._send(400, {"ok": False, "message": "Bad size"})
    f = unique_path(unquote((q.get("name") or ["upload"])[0]))
    if to_sounds:
        if f.suffix.lower() not in SOUND_EXT:
            self.close_connection = True
            return self._send(400, {"ok": False, "message": "Use an MP3 or WAV file"})
        SOUND_DIR.mkdir(exist_ok=True)
        f = SOUND_DIR / f.name
        if f.exists():
            f = SOUND_DIR / f"{f.stem} {int(time.time())}{f.suffix}"
    left = n
    try:
        with open(f, "wb") as out:
            while left > 0:
                chunk = self.rfile.read(min(left, 1024 * 256))
                if not chunk:
                    break
                out.write(chunk)
                left -= len(chunk)
    except Exception as e:
        return self._send(500, {"ok": False, "message": str(e)})
    if left:
        self.close_connection = True
        f.unlink(missing_ok=True)
        return self._send(400, {"ok": False, "message": "Upload interrupted"})
    print("Received from tablet:", f.name)
    self._send(200, {"ok": True, "name": f.name})


Handler._upload = _upload


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def main():
    threading.Thread(target=stats_loop, daemon=True).start()
    if IS_WIN:
        threading.Thread(target=media_loop, daemon=True).start()
        threading.Thread(target=playtime_loop, daemon=True).start()
        threading.Thread(target=timers_loop, daemon=True).start()
        threading.Thread(target=sound_loop, daemon=True).start()
        threading.Thread(target=cliphist_loop, daemon=True).start()
        if config.get("warm"):
            disp_pool.submit(set_warm, config["warm"])
        threading.Thread(target=discord.run, daemon=True).start()
    threading.Thread(target=net_loop, daemon=True).start()
    try:
        make_starter_sounds()
    except Exception as e:
        print("couldn't create starter sounds:", e)
    try:
        server = Server(("0.0.0.0", PORT), Handler)
    except OSError:
        print("Desk Companion is ALREADY RUNNING in another window.")
        print("Close the other black window first, then start this again.")
        if sys.stdin:
            input("Press Enter to close...")
        return
    print("=" * 56)
    print("  PC CONTROL PANEL v7 is running")
    print(f"  On your tablet, open:  http://{lan_ip()}:{PORT}")
    print("  Keep this window open. Close it to stop.")
    print("  Share folder: " + str(share_dir()))
    print("=" * 56)
    if not HAVE_NVSMI:
        print("No NVIDIA tool found - for GPU stats run LibreHardwareMonitor (see README).")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        if sys.stdin:
            input("\nSomething went wrong (see above). Press Enter to close...")
