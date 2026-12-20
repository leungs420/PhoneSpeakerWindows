# 📱🔊 Phone Speaker

**No speakers on your PC and don't want to wear headphones? Use the old phone in your drawer as your PC's speaker.**

Phone Speaker streams everything your Windows PC plays (YouTube, Spotify, games, notifications) to an Android phone over a USB cable, or to any phone or iPhone over Wi-Fi. There's no app to install on the phone: it plays in the phone's web browser.

- 🔌 **Plug and play over USB (Android).** Plug the phone in and the player opens by itself.
- 📶 **Wi-Fi mode** for iPhone, or any phone on the same network: just scan a QR code.
- ⚡ **Low delay:** about 0.1 s, so videos stay in sync.
- 🌙 **Keeps playing with the screen off or locked:** built in on iPhone (iOS 17+), and an optional Background mode on Android.
- 🖥️ **A proper Windows app:** a single `.exe` with no installer, a tray icon and Start with Windows.
- 🪶 **Lightweight and private:** no app store, account or cloud. Audio goes straight from your PC to your phone.

---

## Contents
- [Quick start](#quick-start)
- [What you need](#what-you-need)
- [Setting up your phone](#setting-up-your-phone)
- [Using the app](#using-the-app)
- [Screen off / Background mode](#screen-off--background-mode)
- [Troubleshooting](#troubleshooting)
- [Running from source (Python)](#running-from-source-python)
- [Building the exe yourself](#building-the-exe-yourself)
- [How it works](#how-it-works)
- [Privacy and security](#privacy-and-security)
- [License](#license)

## Quick start

1. **Download `PhoneSpeaker.exe`** from the [Releases](../../releases) page and run it. There's nothing to install.
   - Windows may say *"Windows protected your PC"* because the app isn't code-signed. Click **More info → Run anyway**.
2. **Check the status at the top of the window.** If it says **"No sound to send"**, your PC has no sound output to capture (common on PCs with no speakers). Click **Get VB-CABLE** and see [No sound output](#no-sound-output-vb-cable).
3. **Connect a phone:**
   - **Android (USB):** turn on USB debugging ([how](#android-usb)) and plug the phone in. The player opens on it by itself.
   - **iPhone / any phone (Wi-Fi):** tick **Allow phones on my Wi-Fi** and scan the QR code with the phone's camera.
4. **Tap "Tap to start"** on the phone and play something on the PC. 🎶

## What you need

| | |
|---|---|
| **PC** | Windows 10 or 11 |
| **Phone over USB** | Android 5.0 or newer with Chrome or Firefox, and a USB **data** cable |
| **Phone over Wi-Fi** | Any recent Android phone or iPhone on the same Wi-Fi as the PC |

### No sound output (VB-CABLE)
Phone Speaker records whatever Windows is playing, so Windows needs a sound output, even one nothing is plugged into. If the speaker icon in the taskbar shows a red ✕ or *"No audio output device is installed"*:

1. Download the free [VB-CABLE](https://vb-audio.com/Cable/) virtual audio device and unzip it.
2. Right-click `VBCABLE_Setup_x64.exe` → **Run as administrator** → **Install Driver**, then restart the PC.
3. Set **CABLE Input** as the output: click the speaker icon in the taskbar, or go to Settings → System → Sound → Output.

The app then shows **Sound from: CABLE Input** at the top.

> Changed the output device later? Restart Phone Speaker so it captures the new one.

## Setting up your phone

### Android (USB)
1. On the phone, go to **Settings → About phone** and tap **Build number** 7 times to unlock Developer options.
2. In **Settings → Developer options**, turn on **USB debugging**.
   Also recommended: turn on **Stay awake**, which keeps the screen on while charging.
3. Plug the phone into the PC. The first time, the phone asks *"Allow USB debugging?"*. Tick **Always allow** and tap **OK**.

USB mode uses Google's **adb** tool. If the app says **"USB mode is off: adb wasn't found"**, download [SDK Platform-Tools for Windows](https://developer.android.com/tools/releases/platform-tools) and unzip it **next to `PhoneSpeaker.exe`**, so you have a `platform-tools` folder beside the exe. Then restart the app.

Some phones also need the maker's USB driver on the PC (Samsung, LG, Motorola and others publish one).

### iPhone / any phone (Wi-Fi)
1. In the app, tick **Allow phones on my Wi-Fi**.
2. Scan the QR code with the phone's camera, or type the address shown (like `http://192.168.1.23:8765`) into Safari or Chrome. Don't use `localhost`: on a phone, that means the phone itself.
3. If the page won't load, click **Allow through firewall** (it asks for admin once), and make sure your Wi-Fi is set to **Private** in Windows (Settings → Network & Internet → your network).

> **iPhone tips:** Use the side volume buttons. On iOS 16 or older, the silent switch mutes the page, so flip it to ring.

## Using the app

| | |
|---|---|
| **Status** | The top of the window shows whether it's ready or playing, how many phones are listening, and which sound device it's capturing. |
| **Android over USB** | Lists plugged-in phones. "Open the player on the phone when plugged in" can be turned off. |
| **Wi-Fi** | "Allow phones on my Wi-Fi" shows the QR code, address, a **Copy** button and **Allow through firewall**. |
| **Test beep** | Sends a beep every second instead of PC sound, to check the phone side works. |
| **Start with Windows** | Starts Phone Speaker in the tray when you sign in. |
| **Log** | Shows what's happening, including messages the phone sends back (`Phone … says: …`). |

- **Closing the window** keeps Phone Speaker running in the **tray** (bottom-right, near the clock). Click the icon to open it again, or right-click → **Quit** to exit.
- **Only one copy runs at a time.** Opening the exe again just brings the running copy to the front.
- Your choices are remembered between runs.

## Screen off / Background mode

| Phone | What to do |
|---|---|
| **iPhone (iOS 17+)** | Nothing. It keeps playing with the screen off or locked. |
| **Android** | Turn on **"Keep playing with screen off"** on the phone's page, or turn on **Stay awake** while plugged in. |

Background mode sends the sound as a live MP3 stream, like an internet radio station, which Android keeps playing with the screen off. The trade-off:

| | Normal mode | Background mode |
|---|---|---|
| Delay | ~0.1 s | ~1–2 s (catches itself up if it drifts) |
| Screen | must stay on (Android) | can be off or locked |
| Volume | on-page slider, up to 200% | phone's volume buttons |
| Best for | videos, games | music, podcasts |

If Android stops the sound after a long time with the screen off, go to **Settings → Apps → Chrome → Battery** and set it to **Unrestricted**.

## Troubleshooting

Check the app's status line and **Log** first. They usually say exactly what's wrong.

| Problem | Fix |
|---|---|
| **"No sound to send"** / `Invalid device info` | Windows has no working sound output. Install [VB-CABLE](#no-sound-output-vb-cable), or plug headphones into the PC's jack. |
| **"Windows protected your PC"** | The app isn't code-signed. Click **More info → Run anyway**. |
| **Antivirus blocks the exe** | Some antivirus tools flag unsigned Python-built apps by mistake. Allow it, or [run from source](#running-from-source-python). |
| **Page loads forever (Wi-Fi)** | Windows Firewall. Click **Allow through firewall** and set your network to **Private**. Check that the phone's IP (iPhone: Settings → Wi-Fi → ⓘ) starts the same way as the PC's. Guest networks often block devices from seeing each other. |
| **"USB mode is off: adb wasn't found"** | Put Google's `platform-tools` folder next to `PhoneSpeaker.exe` ([details](#android-usb)). |
| **Phone not detected on USB** | Try another cable, since some are charge-only. Set the phone's USB mode to *File transfer* and install the phone maker's USB driver. |
| **`adb reverse failed`** | The phone is older than Android 5.0. Use Wi-Fi instead. |
| **"Port 8765 is already in use"** | Another program, or the command-line version of Phone Speaker, is using the port. Close it and try again. |
| **"Playing" but no sound** | Raise the phone's **media** volume. On iPhone, check the silent switch (iOS 16 or older). |
| **Sound stops with the screen off (Android)** | Turn on "Keep playing with screen off", or **Stay awake** in Developer options. |

## Running from source (Python)

You don't need this if you use the exe. It's for people who prefer running the Python code or want to change it.

1. Install [Python 3.8+](https://www.python.org/downloads/) and tick **"Add python.exe to PATH"** during install.
2. Download this repository (green **Code** button → **Download ZIP**) and unzip it.
3. For USB, unzip Google's [platform-tools](https://developer.android.com/tools/releases/platform-tools) into the folder.
4. Then either:
   - **App with window and tray:** `pip install -r requirements.txt`, then `python phone_speaker_app.py`
   - **Console version:** double-click **`Start Phone Speaker.bat`** (USB) or **`Start Phone Speaker (Wi-Fi).bat`**. These install the needed libraries automatically. For Wi-Fi, run **`Allow through firewall.bat`** once.

Console options (`python phone_speaker.py [options]`, or add them after a `.bat` name):

| Option | What it does |
|---|---|
| `--lan` | Also accept phones on the same Wi-Fi |
| `--tone` | Play a test beep instead of PC audio |
| `--port 9000` | Use a different port (default `8765`) |
| `--no-open` | Don't auto-open the player on a USB-connected phone |
| `--no-adb` | Don't use adb at all |

## Building the exe yourself

1. Install [Python 3.8+](https://www.python.org/downloads/).
2. Optional: unzip Google's [platform-tools](https://developer.android.com/tools/releases/platform-tools) into the project folder. `adb` is then built into the exe, so USB works with no extra download.
3. Double-click **`build_exe.bat`**. It installs PyInstaller and the libraries, then builds **`dist\PhoneSpeaker.exe`**.

## How it works

```
 Windows audio ──► Phone Speaker ──► USB (adb reverse) or Wi-Fi ──► player page in the phone's browser
 (WASAPI loopback)  tiny web server                                  (Web Audio or <audio>)
```

- **Capture:** [`pyaudiowpatch`](https://github.com/s0d3s/PyAudioWPatch) records the default output device with WASAPI loopback.
- **Transport:** a small built-in web server serves the player page and streams raw 16-bit audio over a WebSocket. It falls back to a plain HTTP stream automatically when a browser or network blocks WebSockets, as some iPhones do.
- **USB:** `adb reverse tcp:8765 tcp:8765` makes `localhost` on the phone tunnel to the PC, so no network is needed.
- **Playback:** the page keeps a ~100 ms buffer and gently adjusts its speed (±0.5%) so the delay stays low without glitches.
- **Background mode:** audio is re-encoded with [`lameenc`](https://github.com/chrisstaite/lameenc) into an endless MP3 stream played by a normal `<audio>` element.

### Files

| File | Purpose |
|---|---|
| `phone_speaker_app.py` | The Windows app (window, QR code, tray icon, single-instance check), built into `PhoneSpeaker.exe` |
| `phone_speaker.py` | The engine (capture, web server, adb handling), also usable on its own from the command line |
| `player.html` | The page that plays audio on the phone |
| `PhoneSpeaker.spec`, `build_exe.bat` | Build `PhoneSpeaker.exe` with PyInstaller |
| `requirements.txt` | Python libraries |
| `assets/` | App icon |
| `Start Phone Speaker.bat`, `Start Phone Speaker (Wi-Fi).bat` | Console launchers (USB / Wi-Fi) |
| `Allow through firewall.bat` | Adds a Windows Firewall rule for port 8765 (asks for admin) |

## Privacy and security

- Nothing leaves your home. There are no accounts, analytics or cloud services.
- **USB only (Wi-Fi off):** Phone Speaker only accepts connections from the PC itself and the USB tunnel.
- **Wi-Fi on:** **any device on your local network** can open the player and hear your PC's audio while it runs. Only use it on networks you trust, such as your home Wi-Fi, not public Wi-Fi.
- The app stores its settings in `%APPDATA%\PhoneSpeaker` and its copy of adb in `%LOCALAPPDATA%\PhoneSpeaker`. **Start with Windows** adds a normal entry to your user's startup apps, and turning it off removes it.
- The firewall rule only opens TCP port 8765. To remove it, run this in an admin command prompt:
  ```
  netsh advfirewall firewall delete rule name="Phone Speaker"
  ```

## License

[MIT](LICENSE). Do whatever you like with it.

adb / Android Platform-Tools, VB-CABLE, `pyaudiowpatch`, `lameenc`, `pystray`, `qrcode` and Pillow are separate projects under their own licenses, and none of them is stored in this repository. A release exe may bundle adb and the Python libraries, as many open-source tools do.
