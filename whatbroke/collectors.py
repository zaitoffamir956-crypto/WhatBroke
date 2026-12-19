"""Read-only providers. None means the source was not observable."""
import os
import platform
import plistlib
import re
import subprocess
from xml.parsers.expat import ExpatError
from pathlib import Path


def command(*args):
    try:
        result = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=20, check=True,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return result.stdout.decode("utf-8", errors="replace").strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def windows():
    import winreg
    version = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
    user = r"Software\Microsoft\Windows\CurrentVersion"
    settings = {}
    for label, path, value in (
        ("Windows · версия", version, "DisplayVersion"),
        ("Windows · сборка", version, "CurrentBuild"),
        ("Windows · ревизия", version, "UBR"),
        ("Светлая тема приложений", user + r"\Themes\Personalize", "AppsUseLightTheme"),
        ("Ручной прокси", user + r"\Internet Settings", "ProxyEnable"),
        ("Скрывать расширения", user + r"\Explorer\Advanced", "HideFileExt"),
    ):
        hive = winreg.HKEY_LOCAL_MACHINE if path == version else winreg.HKEY_CURRENT_USER
        try:
            with winreg.OpenKey(hive, path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
                settings[label] = str(winreg.QueryValueEx(key, value)[0])
        except OSError:
            settings[label] = None
    exe = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    output = command(str(exe), "-NoProfile", "-NonInteractive", "-Command",
                     "Get-CimInstance Win32_QuickFixEngineering -OperationTimeoutSec 15 "
                     "-ErrorAction Stop | Select-Object -ExpandProperty HotFixID")
    updates = {kb: "Установлено" for kb in (output or "").splitlines()
               if re.fullmatch(r"KB[0-9]+", kb)}
    return settings, "Windows KB", updates or None


def mac_history(raw):
    entries = plistlib.loads(raw)
    result = {}
    if not isinstance(entries, list):
        return None
    for item in entries:
        if isinstance(item, dict) and isinstance(item.get("displayName"), str):
            name = item["displayName"].strip()
            if name:
                result[name] = str(item.get("displayVersion") or "Есть запись")
    return result or None


def macos():
    settings = {"macOS": command("/usr/bin/sw_vers", "-productVersion"),
                "Сборка macOS": command("/usr/bin/sw_vers", "-buildVersion")}
    for label, domain, key in (
        ("Скрывать Dock", "com.apple.dock", "autohide"),
        ("Показывать расширения", "NSGlobalDomain", "AppleShowAllExtensions"),
        ("Показывать скрытые файлы", "com.apple.finder", "AppleShowAllFiles"),
    ):
        settings[label] = command("/usr/bin/defaults", "read", domain, key)
    try:
        updates = mac_history(Path("/Library/Receipts/InstallHistory.plist").read_bytes())
    except (OSError, ValueError, plistlib.InvalidFileException, ExpatError, TypeError, OverflowError):
        updates = None
    return settings, "История установок macOS", updates


def packages(source, output):
    result = {}
    for line in (output or "").splitlines():
        columns = line.split()
        if source == "dpkg":
            if len(columns) != 3 or columns[0] != "installed":
                continue
            columns = columns[1:]
        if len(columns) == 2:
            key, version = columns
            result.setdefault(key, set()).add(version)
    return {key: ", ".join(sorted(versions)) for key, versions in result.items()} or None


def linux():
    settings = {"Ядро Linux": platform.release()}
    for label, path in (("Пересылка IPv4", "/proc/sys/net/ipv4/ip_forward"),
                        ("Swappiness", "/proc/sys/vm/swappiness")):
        try:
            settings[label] = Path(path).read_text().strip() or None
        except OSError:
            settings[label] = None
    for label, schema, key in (
        ("Тема GNOME", "org.gnome.desktop.interface", "color-scheme"),
        ("Прокси GNOME", "org.gnome.system.proxy", "mode"),
    ):
        settings[label] = command("/usr/bin/gsettings", "get", schema, key)
    for source, args in (
        ("dpkg", ("/usr/bin/dpkg-query", "-W", "-f=${db:Status-Status} ${binary:Package} ${Version}\\n")),
        ("rpm", ("/usr/bin/rpm", "-qa", "--qf", "%{NAME}.%{ARCH} %{EPOCHNUM}:%{VERSION}-%{RELEASE}\\n")),
        ("pacman", ("/usr/bin/pacman", "-Q")),
    ):
        items = packages(source, command(*args))
        if items:
            return settings, source, items
    return settings, "Пакеты Linux", None


def collect():
    return {"Windows": windows, "Darwin": macos, "Linux": linux}[platform.system()]()
