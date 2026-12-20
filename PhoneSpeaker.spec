# PyInstaller build file for PhoneSpeaker.exe
#   pyinstaller --noconfirm PhoneSpeaker.spec
# If a "platform-tools" folder (Google's adb) sits next to this file, adb is
# bundled into the exe so USB mode works with no extra download.
import os

ADB_FILES = ["adb.exe", "AdbWinApi.dll", "AdbWinUsbApi.dll", "NOTICE.txt"]
datas = [("player.html", "."), ("assets/icon.ico", "assets"), ("assets/icon.png", "assets"),
         ("LICENSE", ".")]
for name in ADB_FILES:
    p = os.path.join("platform-tools", name)
    if os.path.isfile(p):
        datas.append((p, "platform-tools"))

a = Analysis(
    ["phone_speaker_app.py"],
    datas=datas,
    hiddenimports=["pystray._win32", "PIL._tkinter_finder"],
    excludes=["numpy", "matplotlib", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="PhoneSpeaker",
    icon="assets/icon.ico",
    console=False,
    upx=False,
)
