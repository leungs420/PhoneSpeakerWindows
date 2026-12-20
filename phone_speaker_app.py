#!/usr/bin/env python3
"""
Phone Speaker - Windows app (window + tray icon).

Same engine as phone_speaker.py, with a small window instead of a console:
status, a QR code for Wi-Fi phones, firewall / test-beep buttons, start with
Windows, and a tray icon so it can keep running in the background.

Build it into PhoneSpeaker.exe with build_exe.bat (or the GitHub workflow).
License: MIT (see LICENSE)
"""
import json
import os
import queue
import subprocess
import sys
import threading
import webbrowser

import tkinter as tk
from tkinter import ttk, messagebox

import phone_speaker as ps

APP_NAME = "Phone Speaker"
IS_WIN = os.name == "nt"
PORT = 8765
VBCABLE_URL = "https://vb-audio.com/Cable/"
SETTINGS_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "PhoneSpeaker")
SETTINGS_FILE = os.path.join(SETTINGS_DIR, "settings.json")

try:
    from PIL import Image, ImageTk
except ImportError:
    Image = ImageTk = None
try:
    import qrcode
except ImportError:
    qrcode = None

ACCENT = "#2a7de1"
GREEN = "#1f9d55"
RED = "#d64545"
GREY = "#777777"


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------
def load_settings():
    d = {"lan": False, "open_page": True, "close_hint_shown": False}
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            d.update(json.load(f))
    except (OSError, ValueError):
        pass
    return d


def save_settings(d):
    try:
        os.makedirs(SETTINGS_DIR, exist_ok=True)
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=2)
    except OSError:
        pass


def best_url(urls):
    """Pick the address most likely to be the home Wi-Fi one."""
    for prefix in ("http://192.168.", "http://10.", "http://172."):
        for u in urls:
            if u.startswith(prefix):
                return u
    return urls[0] if urls else ""


def autostart_command():
    if ps.FROZEN:
        return '"%s" --minimized' % sys.executable
    pyw = sys.executable.replace("python.exe", "pythonw.exe")
    return '"%s" "%s" --minimized' % (pyw, os.path.abspath(__file__))


def autostart_get():
    if not IS_WIN:
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
            winreg.QueryValueEx(k, "PhoneSpeaker")
            return True
    except OSError:
        return False


def autostart_set(on):
    if not IS_WIN:
        return
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                        r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                        winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, "PhoneSpeaker", 0, winreg.REG_SZ, autostart_command())
        else:
            try:
                winreg.DeleteValue(k, "PhoneSpeaker")
            except OSError:
                pass


def add_firewall_rule(port):
    """One admin prompt: replace our rule, allowing TCP <port> in."""
    if not IS_WIN:
        return False
    import ctypes
    cmd = ('/c netsh advfirewall firewall delete rule name="Phone Speaker" >nul 2>&1 & '
           'netsh advfirewall firewall add rule name="Phone Speaker" dir=in action=allow '
           'protocol=TCP localport=%d profile=any' % port)
    r = ctypes.windll.shell32.ShellExecuteW(None, "runas", "cmd.exe", cmd, None, 0)
    return r > 32  # >32 means it launched (user clicked Yes)


def open_sound_settings():
    if IS_WIN:
        try:
            os.startfile("ms-settings:sound")
        except OSError:
            subprocess.Popen(["control", "mmsys.cpl"])


# --------------------------------------------------------------------------
# single instance
# --------------------------------------------------------------------------
_instance_lock = None  # kept for the whole run; released by the OS when we exit


def acquire_single_instance():
    """True if we're the only copy running (per Windows user session)."""
    global _instance_lock
    if IS_WIN:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = wintypes.HANDLE
        k32.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
        handle = k32.CreateMutexW(None, False, "Local\\PhoneSpeaker.SingleInstance")
        if not handle:
            return True  # can't tell; let the port check catch real conflicts
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            k32.CloseHandle(handle)
            return False
        _instance_lock = handle
        return True
    import fcntl
    os.makedirs(SETTINGS_DIR, exist_ok=True)
    f = open(os.path.join(SETTINGS_DIR, "instance.lock"), "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return False
    _instance_lock = f
    return True


def ask_running_copy_to_show():
    """Ask the copy that's already running to bring its window to the front."""
    import urllib.request
    import time as _time
    for _ in range(6):  # it may be busy (re)starting its server for a moment
        try:
            req = urllib.request.Request("http://127.0.0.1:%d/__show" % PORT,
                                         headers={"X-PhoneSpeaker": "show"})
            with urllib.request.urlopen(req, timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:
            _time.sleep(0.5)
    return False


# --------------------------------------------------------------------------
# the window
# --------------------------------------------------------------------------
class App:
    def __init__(self, start_minimized=False):
        self.settings = load_settings()
        self.engine = None
        self.busy = False
        self.ui_q = queue.Queue()
        self.tray = None
        self.qr_img = None
        self.qr_url = None

        if IS_WIN:
            try:  # crisp text on high-DPI screens
                import ctypes
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except Exception:
                pass

        self.root = root = tk.Tk()
        root.title(APP_NAME)
        root.minsize(460, 560)
        try:
            if IS_WIN:
                root.iconbitmap(os.path.join(ps.RES, "assets", "icon.ico"))
            elif Image:
                self._icon_png = ImageTk.PhotoImage(Image.open(os.path.join(ps.RES, "assets", "icon.png")))
                root.iconphoto(True, self._icon_png)
        except Exception:
            pass

        self.font = ("Segoe UI", 10) if IS_WIN else ("DejaVu Sans", 10)
        self.font_b = (self.font[0], 10, "bold")
        self.font_big = (self.font[0], 14, "bold")
        self.font_small = (self.font[0], 9)
        style = ttk.Style()
        if IS_WIN and "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure("Head.TLabel", font=self.font_b)
        style.configure("Small.TLabel", font=self.font_small, foreground=GREY)
        style.configure("TCheckbutton", font=self.font)
        style.configure("TButton", font=self.font)

        self.v_lan = tk.BooleanVar(value=self.settings["lan"])
        self.v_open = tk.BooleanVar(value=self.settings["open_page"])
        self.v_tone = tk.BooleanVar(value=False)
        self.v_auto = tk.BooleanVar(value=autostart_get())

        self._build()
        ps.LOG_HOOKS.append(lambda line: self.ui_q.put(("log", line)))
        ps.SHOW_HOOKS.append(lambda: self.ui_q.put(("show", None)))
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._setup_tray()

        if start_minimized and self.tray:
            root.withdraw()
        self.restart_engine()
        root.after(150, self._pump)
        root.after(500, self._refresh)

    # ---------------- layout ----------------
    def _build(self):
        root = self.root
        outer = ttk.Frame(root, padding=16)
        outer.pack(fill="both", expand=True)

        # status header
        head = ttk.Frame(outer)
        head.pack(fill="x")
        self.dot = tk.Label(head, text="●", font=(self.font[0], 18), fg=GREY)
        self.dot.pack(side="left")
        txt = ttk.Frame(head)
        txt.pack(side="left", padx=(8, 0), fill="x", expand=True)
        self.l_status = ttk.Label(txt, text="Starting...", font=self.font_big)
        self.l_status.pack(anchor="w")
        self.l_source = ttk.Label(txt, text="", style="Small.TLabel")
        self.l_source.pack(anchor="w")

        # capture problem banner (hidden unless needed)
        self.warn = tk.Frame(outer, bg="#fdecec", padx=10, pady=8)
        self.warn_l = tk.Label(self.warn, bg="#fdecec", fg="#8a1f1f", justify="left", wraplength=400,
                               font=self.font_small, anchor="w",
                               text="Windows has no working sound output to capture. This is common on "
                                    "PCs without speakers. Install the free VB-CABLE driver, restart, and "
                                    "pick \"CABLE Input\" as your sound output.")
        self.warn_l.pack(fill="x")
        wb = tk.Frame(self.warn, bg="#fdecec")
        wb.pack(anchor="w", pady=(6, 0))
        ttk.Button(wb, text="Get VB-CABLE", command=lambda: webbrowser.open(VBCABLE_URL)).pack(side="left")
        if IS_WIN:
            ttk.Button(wb, text="Sound settings", command=open_sound_settings).pack(side="left", padx=6)

        # Android / USB
        self.sec_usb = self._section(outer, "Android over USB")
        self.l_usb = ttk.Label(self.sec_usb, text="", wraplength=410, justify="left", font=self.font)
        self.l_usb.pack(anchor="w")
        ttk.Checkbutton(self.sec_usb, text="Open the player on the phone when plugged in",
                        variable=self.v_open, command=self.on_option).pack(anchor="w", pady=(6, 0))

        # Wi-Fi
        sec = self._section(outer, "iPhone / any phone over Wi-Fi")
        ttk.Checkbutton(sec, text="Allow phones on my Wi-Fi", variable=self.v_lan,
                        command=self.on_option).pack(anchor="w")
        self.wifi = ttk.Frame(sec)
        row = ttk.Frame(self.wifi)
        row.pack(fill="x", pady=(8, 0))
        self.qr = tk.Label(row, bd=0)
        self.qr.pack(side="left")
        right = ttk.Frame(row)
        right.pack(side="left", padx=(12, 0), fill="x", expand=True)
        ttk.Label(right, text="Scan with the phone's camera, or open:", style="Small.TLabel").pack(anchor="w")
        self.e_url = tk.Entry(right, font=(self.font[0], 11, "bold"), relief="flat", readonlybackground="white",
                              fg=ACCENT, width=26)
        self.e_url.pack(anchor="w", pady=(2, 6), fill="x")
        self.e_url.configure(state="readonly")
        b = ttk.Frame(right)
        b.pack(anchor="w")
        ttk.Button(b, text="Copy", command=self.copy_url).pack(side="left")
        if IS_WIN:
            ttk.Button(b, text="Allow through firewall", command=self.on_firewall).pack(side="left", padx=6)
        self.l_wifi_hint = ttk.Label(right, style="Small.TLabel", wraplength=230, justify="left",
                                     text="Page won't load on the phone? Click \"Allow through firewall\" "
                                          "and make sure the phone is on the same Wi-Fi.")
        self.l_wifi_hint.pack(anchor="w", pady=(6, 0))

        # options
        sec = self._section(outer, "Options")
        ttk.Checkbutton(sec, text="Play a test beep instead of PC sound", variable=self.v_tone,
                        command=self.on_option).pack(anchor="w")
        if IS_WIN:
            ttk.Checkbutton(sec, text="Start with Windows (in the tray)", variable=self.v_auto,
                            command=self.on_autostart).pack(anchor="w", pady=(2, 0))

        # log
        sec = self._section(outer, "Log", expand=True)
        lf = ttk.Frame(sec)
        lf.pack(fill="both", expand=True)
        self.log = tk.Text(lf, height=7, wrap="word", font=("Consolas", 9) if IS_WIN else ("DejaVu Sans Mono", 8),
                           relief="flat", bg="#f4f4f4", fg="#333", state="disabled")
        sb = ttk.Scrollbar(lf, command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        self.log.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

    def _section(self, parent, title, expand=False):
        f = ttk.Frame(parent)
        f.pack(fill="both" if expand else "x", expand=expand, pady=(16, 0))
        ttk.Label(f, text=title, style="Head.TLabel").pack(anchor="w")
        ttk.Separator(f).pack(fill="x", pady=(3, 8))
        return f

    # ---------------- engine control ----------------
    def restart_engine(self):
        if self.busy:
            return
        self.busy = True
        lan, tone, open_page = self.v_lan.get(), self.v_tone.get(), self.v_open.get()

        def work():
            old = self.engine
            if old:
                old.stop()
            eng = ps.Engine(port=PORT, lan=lan, tone=tone, use_adb=True, open_page=open_page)
            eng.start()
            self.ui_q.put(("engine", eng))
        threading.Thread(target=work, daemon=True).start()

    def on_option(self):
        self.settings["lan"] = self.v_lan.get()
        self.settings["open_page"] = self.v_open.get()
        save_settings(self.settings)
        self.qr_url = None
        self.restart_engine()

    def on_autostart(self):
        try:
            autostart_set(self.v_auto.get())
        except OSError as e:
            messagebox.showerror(APP_NAME, "Couldn't change the startup setting:\n%s" % e)
            self.v_auto.set(autostart_get())

    def on_firewall(self):
        if add_firewall_rule(PORT):
            ps.log("Firewall rule added for port %d (phones on your Wi-Fi can connect)." % PORT)
        else:
            ps.log("Firewall rule not added (the admin prompt was cancelled).")

    def copy_url(self):
        u = self.e_url.get()
        if u:
            self.root.clipboard_clear()
            self.root.clipboard_append(u)
            ps.log("Copied %s" % u)

    # ---------------- periodic UI updates ----------------
    def _pump(self):
        try:
            while True:
                kind, val = self.ui_q.get_nowait()
                if kind == "log":
                    self.log.configure(state="normal")
                    self.log.insert("end", val + "\n")
                    if int(self.log.index("end-1c").split(".")[0]) > 500:
                        self.log.delete("1.0", "100.0")
                    self.log.see("end")
                    self.log.configure(state="disabled")
                elif kind == "engine":
                    self.engine = val
                    self.busy = False
                    if val.error:
                        messagebox.showwarning(APP_NAME, val.error + "\n\nIf the command-line version "
                                               "(phone_speaker.py) is running, close it first.")
                    self._refresh(reschedule=False)
                elif kind == "show":
                    self.show()
                elif kind == "quit":
                    self.quit()
                    return
        except queue.Empty:
            pass
        self.root.after(150, self._pump)

    def _refresh(self, reschedule=True):
        eng = self.engine
        if self.busy or eng is None:
            self.dot.configure(fg=GREY)
            self.l_status.configure(text="Starting...")
        elif eng.error:
            self.dot.configure(fg=RED)
            self.l_status.configure(text="Not running")
            self.l_source.configure(text=eng.error)
        else:
            n = eng.hub.listeners()
            hub = eng.hub
            if hub.capture_error:
                self.dot.configure(fg=RED)
                self.l_status.configure(text="No sound to send")
                self.l_source.configure(text="Capture problem: " + hub.capture_error)
            else:
                self.dot.configure(fg=GREEN if n else ACCENT)
                self.l_status.configure(text=("Playing on %d phone%s" % (n, "" if n == 1 else "s")) if n
                                        else "Ready: waiting for a phone")
                self.l_source.configure(text=("Sound from: " + hub.capture_name) if hub.capture_name
                                        else "Looking for the PC's sound output...")
            if hub.capture_error and not self.warn.winfo_ismapped():
                self.warn.pack(fill="x", pady=(12, 0), after=self.dot.master)
            elif not hub.capture_error and self.warn.winfo_ismapped():
                self.warn.pack_forget()

            # USB
            if not eng.adb_path:
                self.l_usb.configure(text="USB mode is off: adb wasn't found. Put Google's 'platform-tools' "
                                          "folder next to Phone Speaker, or use Wi-Fi.")
            elif eng.phones:
                self.l_usb.configure(text="\n".join("📱 %s: %s" % (s, st) for s, st in eng.phones.items()))
            else:
                self.l_usb.configure(text="Plug in an Android phone that has USB debugging turned on.\n"
                                          "The player opens on it automatically.")

            # Wi-Fi
            if eng.lan:
                if not self.wifi.winfo_ismapped():
                    self.wifi.pack(fill="x")
                url = best_url(eng.urls())
                if url != self.qr_url:
                    self._set_url(url)
            elif self.wifi.winfo_ismapped():
                self.wifi.pack_forget()

            if self.tray:
                try:
                    self.tray.title = "%s: %s" % (APP_NAME, self.l_status.cget("text"))
                except Exception:
                    pass
        if reschedule:
            self.root.after(700, self._refresh)

    def _set_url(self, url):
        self.qr_url = url
        self.e_url.configure(state="normal")
        self.e_url.delete(0, "end")
        self.e_url.insert(0, url or "No Wi-Fi address found (run ipconfig)")
        self.e_url.configure(state="readonly")
        if url and qrcode and ImageTk:
            img = qrcode.make(url, border=2).get_image().convert("RGB").resize((150, 150), Image.NEAREST)
            self.qr_img = ImageTk.PhotoImage(img)
            self.qr.configure(image=self.qr_img, text="")
        else:
            self.qr.configure(image="", text="")

    # ---------------- tray / window ----------------
    def _setup_tray(self):
        try:
            import pystray
        except Exception:
            return  # no tray: closing the window quits
        try:
            img = Image.open(os.path.join(ps.RES, "assets", "icon.png")).resize((64, 64))
            menu = pystray.Menu(
                pystray.MenuItem("Open Phone Speaker", lambda: self.ui_q.put(("show", None)), default=True),
                pystray.MenuItem("Quit", lambda: self.ui_q.put(("quit", None))),
            )
            self.tray = pystray.Icon("PhoneSpeaker", img, APP_NAME, menu)
            self.tray.run_detached()
        except Exception:
            self.tray = None

    def show(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def on_close(self):
        if not self.tray:
            self.quit()
            return
        self.root.withdraw()
        if not self.settings.get("close_hint_shown"):
            self.settings["close_hint_shown"] = True
            save_settings(self.settings)
            try:
                self.tray.notify("Still running in the tray. Right-click the icon to quit.", APP_NAME)
            except Exception:
                pass

    def quit(self):
        if self.tray:
            try:
                self.tray.stop()
            except Exception:
                pass
        if self.engine:
            self.engine.stop()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def main():
    if not acquire_single_instance():
        # Another copy is running: bring it to the front instead of starting twice.
        if not ask_running_copy_to_show() and "--minimized" not in sys.argv:
            r = tk.Tk()
            r.withdraw()
            messagebox.showinfo(APP_NAME, "Phone Speaker is already running.\n\n"
                                "Look for its icon in the tray (bottom-right, near the clock).")
            r.destroy()
        return
    App(start_minimized="--minimized" in sys.argv).run()


if __name__ == "__main__":
    main()
