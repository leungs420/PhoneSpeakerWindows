#!/usr/bin/env python3
"""
Phone Speaker - use an old phone as the speaker for a Windows PC.

  1. Captures whatever Windows is playing (WASAPI loopback of the default output).
  2. Serves a small player page and streams the audio to it (WebSocket, with a
     plain HTTP stream fallback, plus an MP3 "radio" stream for background play).
  3. Android over USB: `adb reverse` tunnels the phone's localhost to the PC, and
     the player opens on the phone automatically when it's plugged in.
  4. Wi-Fi (--lan): any phone or iPhone on the same network can open the player.

Usage
  python phone_speaker.py            # USB (Android)
  python phone_speaker.py --lan      # also allow phones / iPhones on the same Wi-Fi
  python phone_speaker.py --tone     # play a test beep instead of PC audio

License: MIT (see LICENSE)
"""
import argparse
import array
import asyncio
import base64
import hashlib
import json
import math
import os
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time

FROZEN = getattr(sys, "frozen", False)
HERE = os.path.dirname(os.path.abspath(sys.executable if FROZEN else __file__))  # folder of the .py / .exe
RES = getattr(sys, "_MEIPASS", HERE)                                              # bundled resources
HTML_PATH = os.path.join(RES, "player.html")
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


LOG_HOOKS = []
SHOW_HOOKS = []  # called when a second copy of the app asks the first to show itself


def log(msg):
    line = time.strftime("[%H:%M:%S] ") + msg
    if sys.stdout is not None:
        try:
            print(line, flush=True)
        except Exception:
            pass
    for hook in list(LOG_HOOKS):
        try:
            hook(line)
        except Exception:
            pass


# --------------------------------------------------------------------------
# WebSocket helpers (tiny RFC 6455 server, no extra dependencies)
# --------------------------------------------------------------------------
def ws_frame(payload, opcode):
    n = len(payload)
    head = bytes([0x80 | opcode])
    if n < 126:
        head += bytes([n])
    elif n < 65536:
        head += bytes([126]) + struct.pack(">H", n)
    else:
        head += bytes([127]) + struct.pack(">Q", n)
    return head + payload


class Client:
    """One listening phone. kind='ws' (WebSocket) or 'raw' (plain HTTP stream fallback)."""
    def __init__(self, writer, kind):
        self.writer = writer
        self.kind = kind
        self.q = asyncio.Queue(maxsize=40)  # ~0.8 s of audio max in flight

    def push(self, frame):
        if self.q.full():  # slow client: drop oldest so latency stays low
            try:
                self.q.get_nowait()
            except asyncio.QueueEmpty:
                pass
        self.q.put_nowait(frame)

    async def sender(self):
        while True:
            frame = await self.q.get()
            if frame is None:  # end of stream (format changed for raw clients)
                self.writer.close()
                return
            self.writer.write(frame)
            await self.writer.drain()


class Hub:
    def __init__(self):
        self.clients = set()
        self.fmt = None          # (rate, channels)
        self.fmt_frame = None
        self.last_push = 0.0
        self.mp3 = Mp3Stream()
        self.capture_name = ""   # what we're recording from (for the GUI)
        self.capture_error = ""

    def listeners(self):
        return len(self.clients) + len(self.mp3.clients)

    def raw_header(self):
        return struct.pack("<II", self.fmt[0], self.fmt[1])

    def set_format(self, rate, channels):
        self.fmt = (rate, channels)
        self.mp3.set_format(rate, channels)
        msg = json.dumps({"rate": rate, "channels": channels}).encode()
        self.fmt_frame = ws_frame(msg, 0x1)
        for c in list(self.clients):
            # raw streams can't change format mid-way: end them, the page reconnects
            c.push(self.fmt_frame if c.kind == "ws" else None)

    def set_error(self, text):
        frame = ws_frame(json.dumps({"error": text}).encode(), 0x1)
        self.fmt_frame = frame  # new pages get the error right away
        self.fmt = None
        for c in list(self.clients):
            c.push(frame if c.kind == "ws" else None)
        self.mp3.fmt = None
        for c in list(self.mp3.clients):
            c.push(None)

    def push_audio(self, data, real=True):
        if real:
            self.mp3.feed(data)
        self.last_push = time.time()
        if not self.clients:
            return
        frame = ws_frame(data, 0x2)
        for c in list(self.clients):
            c.push(frame if c.kind == "ws" else data)

    async def keepalive(self):
        """Windows sends nothing while the PC is silent; send a little silence so
        connections don't look dead to the phone, router or Safari."""
        while True:
            await asyncio.sleep(0.5)
            if self.fmt and self.clients and time.time() - self.last_push > 1.0:
                rate, ch = self.fmt
                self.push_audio(bytes(2 * ch * (rate // 50)), real=False)


class Mp3Stream:
    """Background mode: re-encodes the audio as an endless MP3 'radio' stream.
    Phones keep playing this with the screen off, unlike Web Audio."""
    def __init__(self):
        self.clients = set()
        self.enc = None
        self.fmt = None
        self.last_fill = 0.0
        self.last_real = 0.0
        try:
            import lameenc  # noqa: F401
            self.available = True
        except ImportError:
            self.available = False

    def _encoder(self, rate):
        import lameenc
        e = lameenc.Encoder()
        e.set_bit_rate(192)
        e.set_in_sample_rate(rate)
        e.set_channels(2)
        e.set_quality(5)
        return e

    def set_format(self, rate, ch):
        self.fmt = (rate, ch)
        self.enc = self._encoder(rate) if self.available else None

    def _stereo(self, data):
        rate, ch = self.fmt
        if ch == 2:
            return data
        a = array.array("h")
        a.frombytes(data)
        if ch == 1:
            out = array.array("h", bytes(len(a) * 4))
            out[0::2] = a
            out[1::2] = a
        else:  # surround: keep front left/right
            out = array.array("h", bytes((len(a) // ch) * 4))
            out[0::2] = a[0::ch]
            out[1::2] = a[1::ch]
        return out.tobytes()

    def feed(self, data, real=True):
        if not self.clients or not self.enc:
            return
        now = time.time()
        self.last_fill = now
        if real:
            self.last_real = now
        mp3 = self.enc.encode(self._stereo(data))
        if mp3:
            for c in list(self.clients):
                c.push(bytes(mp3))

    async def filler(self):
        """A radio stream must never pause, so fill silent gaps with real-time silence."""
        while True:
            await asyncio.sleep(0.05)
            if not self.clients or not self.fmt:
                self.last_fill = time.time()
                continue
            now = time.time()
            if now - self.last_real > 0.12:
                gap = min(now - self.last_fill, 0.5)
                rate, ch = self.fmt
                frames = int(rate * gap)
                if frames > 0:
                    self.feed(bytes(frames * ch * 2), real=False)


async def handle_conn(reader, writer, hub):
    peer = writer.get_extra_info("peername")
    try:
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
    except Exception:
        writer.close()
        return
    lines = head.decode("latin-1").split("\r\n")
    try:
        _method, path, _ = lines[0].split(" ", 2)
    except ValueError:
        writer.close()
        return
    headers = {}
    for ln in lines[1:]:
        if ":" in ln:
            k, v = ln.split(":", 1)
            headers[k.strip().lower()] = v.strip()

    if path.startswith("/ws"):
        log("WebSocket request from %s (Upgrade: %s, Version: %s)" % (
            peer[0], headers.get("upgrade", "-"), headers.get("sec-websocket-version", "-")))
    if headers.get("upgrade", "").lower() == "websocket" and path.startswith("/ws"):
        key = headers.get("sec-websocket-key", "")
        accept = base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest())
        writer.write(
            b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
            b"Connection: Upgrade\r\nSec-WebSocket-Accept: " + accept + b"\r\n\r\n"
        )
        await writer.drain()
        sock = writer.get_extra_info("socket")
        if sock is not None:
            try:
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError:
                pass
        client = Client(writer, "ws")
        if hub.fmt_frame:
            client.push(hub.fmt_frame)
        hub.clients.add(client)
        log("Phone connected via WebSocket from %s (%d listening)" % (peer[0], len(hub.clients)))
        task = asyncio.ensure_future(client.sender())
        try:
            while True:  # we ignore what the phone sends, except "close"
                data = await reader.read(4096)
                if not data or (data[0] & 0x0F) == 0x8:
                    break
        except Exception:
            pass
        finally:
            hub.clients.discard(client)
            task.cancel()
            writer.close()
            log("Phone disconnected (%d listening)" % len(hub.clients))
        return

    route = path.split("?")[0]
    if route == "/__show" and peer[0] == "127.0.0.1" and headers.get("x-phonespeaker") == "show":
        for hook in list(SHOW_HOOKS):
            try:
                hook()
            except Exception:
                pass
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
        await writer.drain()
        writer.close()
        return
    if route not in ("/log", "/favicon.ico", "/", "/index.html"):
        log("Request %s %s from %s (Upgrade: %s)" % (_method, route, peer[0], headers.get("upgrade", "-")))
    if route == "/stream":
        if not hub.fmt:
            writer.write(b"HTTP/1.1 503 No audio yet\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            writer.close()
            return
        writer.write(
            b"HTTP/1.1 200 OK\r\nContent-Type: application/octet-stream\r\n"
            b"Cache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\n"
            b"Connection: close\r\n\r\n" + hub.raw_header()
        )
        await writer.drain()
        client = Client(writer, "raw")
        hub.clients.add(client)
        log("Phone connected via HTTP stream from %s (%d listening)" % (peer[0], len(hub.clients)))
        task = asyncio.ensure_future(client.sender())
        try:
            while not task.done():
                data = await reader.read(4096)
                if not data:
                    break
        except Exception:
            pass
        finally:
            hub.clients.discard(client)
            task.cancel()
            writer.close()
            log("Phone disconnected (%d listening)" % len(hub.clients))
        return

    if route == "/live.mp3":
        log("Background stream requested by %s (Range: %s)" % (peer[0], headers.get("range", "none")))
        m = hub.mp3
        if not m.available or not m.fmt:
            why = (b"MP3 encoder missing: run  pip install lameenc" if not m.available
                   else b"No audio source yet")
            log("Background mode unavailable: %s" % why.decode())
            writer.write(b"HTTP/1.1 503 Unavailable\r\nContent-Type: text/plain\r\nContent-Length: "
                         + str(len(why)).encode() + b"\r\nConnection: close\r\n\r\n" + why)
            writer.close()
            return
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: audio/mpeg\r\n"
                     b"Cache-Control: no-cache, no-store\r\nicy-name: Phone Speaker\r\n"
                     b"Connection: close\r\n\r\n")
        await writer.drain()
        client = Client(writer, "mp3")
        client.q = asyncio.Queue(maxsize=200)
        if not m.clients:
            m.enc = m._encoder(m.fmt[0])  # fresh encoder for a clean stream start
        m.clients.add(client)
        log("Phone connected in BACKGROUND mode from %s" % peer[0])
        task = asyncio.ensure_future(client.sender())
        try:
            while not task.done():
                data = await reader.read(4096)
                if not data:
                    break
        except Exception:
            pass
        finally:
            m.clients.discard(client)
            task.cancel()
            writer.close()
            log("Background-mode phone disconnected")
        return

    if route.startswith("/ws"):
        log("WebSocket request from %s was malformed (Upgrade header: %r)"
            % (peer[0], headers.get("upgrade")))
    elif route in ("/", "/index.html"):
        log("Player page opened by %s" % peer[0])
    elif route == "/favicon.ico":
        pass
    elif route == "/log":  # the page reports what it's doing, for troubleshooting
        log("Phone %s says: %s" % (peer[0], __import__("urllib.parse").parse.unquote(path.split("?", 1)[-1].split("&_=")[0])[:300]))

    if route in ("/", "/index.html"):
        try:
            with open(HTML_PATH, "rb") as f:
                body = f.read()
            status = b"200 OK"
        except OSError:
            body, status = b"player.html is missing next to phone_speaker.py", b"500 Error"
        ctype = b"text/html; charset=utf-8"
    else:
        body, status, ctype = b"Not found", b"404 Not Found", b"text/plain"
    writer.write(
        b"HTTP/1.1 " + status + b"\r\nContent-Type: " + ctype +
        b"\r\nCache-Control: no-store\r\nContent-Length: " + str(len(body)).encode() +
        b"\r\nConnection: close\r\n\r\n" + body
    )
    try:
        await writer.drain()
    finally:
        writer.close()


# --------------------------------------------------------------------------
# Audio sources
# --------------------------------------------------------------------------
def loopback_thread(loop, hub, stop):
    """Capture Windows' default output with WASAPI loopback (pyaudiowpatch)."""
    try:
        import pyaudiowpatch as pyaudio
    except ImportError:
        log("ERROR: pyaudiowpatch is not installed. Run:  pip install pyaudiowpatch")
        log("       (or start with --tone to test without it)")
        return
    p = pyaudio.PyAudio()
    while not stop.is_set():
        stream = None
        try:
            dev = p.get_default_wasapi_loopback()
            rate = int(dev["defaultSampleRate"])
            ch = int(dev["maxInputChannels"]) or 2
            chunk = rate // 50  # 20 ms
            stream = p.open(format=pyaudio.paInt16, channels=ch, rate=rate, input=True,
                            input_device_index=dev["index"], frames_per_buffer=chunk)
            log("Capturing: %s (%d Hz, %d ch)" % (dev["name"], rate, ch))
            hub.capture_name, hub.capture_error = dev["name"], ""
            loop.call_soon_threadsafe(hub.set_format, rate, ch)
            while not stop.is_set():
                data = stream.read(chunk, exception_on_overflow=False)
                loop.call_soon_threadsafe(hub.push_audio, data)
        except Exception as e:
            if stop.is_set():
                break
            hub.capture_name, hub.capture_error = "", str(e)
            log("Capture problem: %s" % e)
            log("Windows has no working sound output to capture. Fix: install VB-CABLE "
                "(https://vb-audio.com/Cable/), or plug headphones into the PC's jack. "
                "Retrying every 3 s...")
            loop.call_soon_threadsafe(hub.set_error,
                "The PC has no working sound output to capture. Install VB-CABLE on the PC "
                "(see README) or plug something into its headphone jack.")
            time.sleep(3)
            try:  # refresh device list before retrying
                p.terminate()
            except Exception:
                pass
            p = pyaudio.PyAudio()
        finally:
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass
    p.terminate()


def tone_thread(loop, hub, stop):
    """Test signal: a beep every second, no capture needed."""
    rate, ch, chunk = 48000, 2, 960
    loop.call_soon_threadsafe(hub.set_format, rate, ch)
    log("Test tone mode: you should hear a beep every second.")
    hub.capture_name, hub.capture_error = "Test beep", ""
    n = 0
    t0 = time.perf_counter()
    while not stop.is_set():
        buf = bytearray()
        for i in range(chunk):
            t = (n + i) / rate
            on = (t % 1.0) < 0.25
            v = int(9000 * math.sin(2 * math.pi * 660 * t)) if on else 0
            buf += struct.pack("<hh", v, v)
        n += chunk
        try:
            loop.call_soon_threadsafe(hub.push_audio, bytes(buf))
        except RuntimeError:  # engine stopped
            return
        wait = t0 + n / rate - time.perf_counter()
        if wait > 0:
            time.sleep(wait)


# --------------------------------------------------------------------------
# ADB: tunnel the phone's localhost to the PC whenever a phone is plugged in
# --------------------------------------------------------------------------
ADB_FILES = ("adb.exe", "AdbWinApi.dll", "AdbWinUsbApi.dll")


def find_adb():
    """adb next to the script/exe, a copy unpacked from the exe, or one on PATH."""
    for d in (os.path.join(HERE, "platform-tools"), HERE):
        for n in ("adb.exe", "adb"):
            p = os.path.join(d, n)
            if os.path.isfile(p):
                return p
    bundled = os.path.join(RES, "platform-tools")
    if FROZEN and os.path.isfile(os.path.join(bundled, "adb.exe")):
        # The exe unpacks to a temp folder that is deleted on exit, but adb keeps a
        # background server running, so give it a permanent home first.
        home = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "PhoneSpeaker", "platform-tools")
        try:
            os.makedirs(home, exist_ok=True)
            for n in os.listdir(bundled):
                src, dst = os.path.join(bundled, n), os.path.join(home, n)
                if not os.path.isfile(dst) or os.path.getsize(dst) != os.path.getsize(src):
                    shutil.copy2(src, dst)
            return os.path.join(home, "adb.exe")
        except OSError as e:
            log("Couldn't unpack adb: %s" % e)
    return shutil.which("adb")


def adb(adb_path, *args, timeout=15):
    try:
        r = subprocess.run([adb_path] + list(args), capture_output=True, text=True,
                           timeout=timeout, creationflags=CREATE_NO_WINDOW)
        return r.returncode, (r.stdout + r.stderr).strip()
    except Exception as e:
        return 1, str(e)


def adb_watch(adb_path, port, open_page, stop, phones=None):
    """Tunnel the phone's localhost to the PC whenever an Android phone is plugged in.
    `phones` (a dict) is kept up to date as {serial: state} for the GUI."""
    phones = {} if phones is None else phones
    adb(adb_path, "start-server", timeout=30)
    ready, warned = set(), set()
    log("Waiting for an Android phone on USB...")
    while not stop.is_set():
        _, out = adb(adb_path, "devices")
        seen = {}
        for ln in out.splitlines()[1:]:
            parts = ln.split()
            if len(parts) >= 2:
                seen[parts[0]] = parts[1]
        for serial, state in seen.items():
            if state == "device" and serial not in ready:
                code, msg = adb(adb_path, "-s", serial, "reverse",
                                "tcp:%d" % port, "tcp:%d" % port)
                if code != 0:
                    log("adb reverse failed on %s: %s" % (serial, msg))
                    log("  (USB mode needs Android 5.0+. Use Wi-Fi instead.)")
                    ready.add(serial)
                    phones[serial] = "too old for USB"
                    continue
                log("Phone %s ready: USB tunnel on port %d" % (serial, port))
                phones[serial] = "connected"
                if open_page:
                    adb(adb_path, "-s", serial, "shell", "am", "start", "-a",
                        "android.intent.action.VIEW", "-d", "http://localhost:%d/" % port)
                    log("Opened the player on the phone. Tap the big button there.")
                ready.add(serial)
                warned.discard(serial)
            elif state == "unauthorized":
                phones[serial] = "waiting for 'Allow USB debugging' on the phone"
                if serial not in warned:
                    log("Phone %s is asking for permission: tick 'Always allow' and tap OK "
                        "on the phone's 'Allow USB debugging?' popup." % serial)
                    warned.add(serial)
        for serial in list(phones):
            if serial not in seen:
                phones.pop(serial, None)
        for serial in list(ready):
            if seen.get(serial) != "device":
                ready.discard(serial)
                log("Phone %s unplugged." % serial)
        stop.wait(2)


def lan_ips():
    ips = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith(("127.", "169.254.")))


class Engine:
    """Runs the whole thing in a background thread so a GUI can start/stop it."""

    def __init__(self, port=8765, lan=False, tone=False, use_adb=True, open_page=True):
        self.port, self.lan, self.tone = port, lan, tone
        self.use_adb, self.open_page = use_adb, open_page
        self.hub = Hub()
        self.phones = {}
        self.adb_path = None
        self.error = ""
        self.loop = None
        self.server = None
        self.stop_evt = threading.Event()
        self.thread = None
        self.started = threading.Event()

    def urls(self):
        return ["http://%s:%d" % (ip, self.port) for ip in lan_ips()] if self.lan else []

    def start(self, wait=True):
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        if wait:
            self.started.wait(5)
        return not self.error

    def _run(self):
        self.loop = loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        host = "0.0.0.0" if self.lan else "127.0.0.1"
        try:
            self.server = loop.run_until_complete(asyncio.start_server(
                lambda r, w: handle_conn(r, w, self.hub), host, self.port))
        except OSError as e:
            self.error = ("Port %d is already in use. Is Phone Speaker already running?" % self.port
                          if getattr(e, "errno", None) in (48, 98, 10048) else str(e))
            log("Couldn't start: %s" % self.error)
            self.started.set()
            loop.close()
            return
        tasks = [asyncio.ensure_future(self.hub.keepalive()),
                 asyncio.ensure_future(self.hub.mp3.filler())]
        if not self.hub.mp3.available:
            log("Background (screen-off) mode is off: run  pip install lameenc  to enable it.")

        src = tone_thread if self.tone or os.name != "nt" else loopback_thread
        if src is tone_thread and not self.tone:
            log("Not on Windows, using test tone.")
        threading.Thread(target=src, args=(loop, self.hub, self.stop_evt), daemon=True).start()

        if self.use_adb:
            self.adb_path = find_adb()
            if self.adb_path:
                log("Using adb: %s" % self.adb_path)
                threading.Thread(target=adb_watch, daemon=True, args=(
                    self.adb_path, self.port, self.open_page, self.stop_evt, self.phones)).start()
            else:
                log("adb not found, so USB mode is off. Put the 'platform-tools' folder next to "
                    "Phone Speaker (see README), or use Wi-Fi.")
        self.started.set()
        try:
            loop.run_forever()
        finally:
            self.server.close()
            for t in tasks:
                t.cancel()
            for t in asyncio.all_tasks(loop):
                t.cancel()
            try:
                loop.run_until_complete(asyncio.sleep(0.1))
            except Exception:
                pass
            loop.close()

    def stop(self):
        self.stop_evt.set()
        if self.loop and not self.loop.is_closed():
            try:
                self.loop.call_soon_threadsafe(self.loop.stop)
            except RuntimeError:
                pass
        if self.thread:
            self.thread.join(5)


def main():
    ap = argparse.ArgumentParser(description="Use an old phone as a PC speaker over USB or Wi-Fi.")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--tone", action="store_true", help="send a test beep instead of PC audio")
    ap.add_argument("--lan", action="store_true", help="also accept phones on the same Wi-Fi")
    ap.add_argument("--no-adb", action="store_true", help="don't use adb at all")
    ap.add_argument("--no-open", action="store_true", help="don't auto-open the page on the phone")
    args = ap.parse_args()

    eng = Engine(args.port, args.lan, args.tone, not args.no_adb, not args.no_open)
    print("=" * 60)
    print(" Phone Speaker running on port %d   (Ctrl+C to quit)" % args.port)
    if args.lan:
        urls = eng.urls()
        print(" On the phone (same Wi-Fi), open this in Safari / Chrome:")
        for u in urls:
            print("     " + u)
        if len(urls) > 1:
            print(" (Several addresses: the one starting like your router, usually 192.168.x.x, is it.)")
        if not urls:
            print(" Couldn't find this PC's Wi-Fi address. Run 'ipconfig' and use the IPv4 Address.")
        print(" Not 'localhost': on the phone that means the phone itself.")
    else:
        print(" USB mode (Android). For iPhone / Wi-Fi use 'Start Phone Speaker (Wi-Fi).bat'.")
    print("=" * 60, flush=True)
    if not eng.start():
        sys.exit(1)
    try:
        while eng.thread.is_alive():
            eng.thread.join(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        eng.stop()
        log("Bye.")


if __name__ == "__main__":
    main()
