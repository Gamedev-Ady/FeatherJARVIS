import configparser
import os
import re
import shutil
import subprocess
import time
from pathlib import Path


ALIASES = {
    "calculator": "KCalc",
    "godot": "Godot Engine",
    "code editor": "Visual Studio Code",
    "code": "Visual Studio Code",
    "my browser": "Firefox",
    "fire fox": "Firefox",
    "mozilla firefox": "Firefox",
    "browser": "Firefox",
    "web browser": "Firefox",
    "internet browser": "Firefox",
    "music player": "Elisa",
    "file manager": "Dolphin",
    "files": "Dolphin",
    "terminal": "Konsole",
    "settings": "System Settings",
    "system settings": "System Settings",
    "pdf reader": "Okular",
    "archive manager": "Ark",
    "screenshot tool": "Spectacle",
    "paint": "KolourPaint",
    "system monitor": "System Monitor",
}


def normalize(text):
    return " ".join(text.lower().strip().split())


def application_directories():
    home = Path.home()

    return [
        home / ".local/share/applications",
        home / ".local/share/flatpak/exports/share/applications",
        Path("/usr/local/share/applications"),
        Path("/var/lib/flatpak/exports/share/applications"),
        Path("/usr/share/applications"),
    ]


def read_desktop_entry(path, desktop_id):
    parser = configparser.ConfigParser(
        interpolation=None,
        strict=False
    )
    parser.optionxform = str

    try:
        parser.read(path, encoding="utf-8")
        entry = parser["Desktop Entry"]
    except (OSError, KeyError, configparser.Error):
        return None

    if entry.get("Type", "Application") != "Application":
        return None

    if entry.get("Hidden", "false").lower() == "true":
        return None

    if entry.get("NoDisplay", "false").lower() == "true":
        return None

    try_exec = entry.get("TryExec")

    if try_exec and shutil.which(try_exec) is None:
        return None

    name = entry.get("Name", "").strip()

    if not name:
        return None

    aliases = {
        normalize(name),
        normalize(path.stem)
    }

    generic_name = entry.get("GenericName", "").strip()

    if generic_name:
        aliases.add(normalize(generic_name))

    full_name = entry.get("X-GNOME-FullName", "").strip()

    if full_name:
        aliases.add(normalize(full_name))

    for keyword in entry.get("Keywords", "").split(";"):
        keyword = normalize(keyword)

        if keyword:
            aliases.add(keyword)

    aliases.discard("")

    return {
        "name": name,
        "desktop_id": desktop_id,
        "aliases": aliases
    }


def discover_applications():
    applications = {}
    seen_ids = set()

    for directory in application_directories():
        if not directory.is_dir():
            continue

        for path in directory.rglob("*.desktop"):
            relative_path = path.relative_to(directory)

            desktop_id = str(relative_path.with_suffix(""))
            desktop_id = desktop_id.replace("/", "-")

            if desktop_id in seen_ids:
                continue

            application = read_desktop_entry(path, desktop_id)

            if application is None:
                continue

            applications[desktop_id] = application
            seen_ids.add(desktop_id)

    return applications


_APPLICATIONS = None


def get_applications():
    global _APPLICATIONS

    if _APPLICATIONS is None:
        print("[JARVIS] Discovering installed applications...")
        _APPLICATIONS = discover_applications()

        print(
            f"[JARVIS] Discovered {len(_APPLICATIONS)} applications."
        )

    return _APPLICATIONS


def choose_application(candidates):
    if not candidates:
        return None

    if len(candidates) == 1:
        return candidates[0]["desktop_id"]

    # Prefer desktop IDs without numeric duplicate suffixes.
    candidates.sort(
        key=lambda app: (
            bool(re.search(r"-\d+$", app["desktop_id"])),
            app["desktop_id"].lower()
        )
    )

    return candidates[0]["desktop_id"]


def resolve_application(request):
    request = normalize(request)

    if not request:
        return None

    applications = get_applications()

    # Explicit aliases take priority.
    preferred_name = ALIASES.get(request)

    if preferred_name:
        candidates = [
            app for app in applications.values()
            if normalize(app["name"]) == normalize(preferred_name)
        ]

        return choose_application(candidates)

    # Exact application name.
    candidates = [
        app for app in applications.values()
        if normalize(app["name"]) == request
    ]

    if candidates:
        return choose_application(candidates)

    # Desktop filename, generic name and keyword matches.
    candidates = [
        app for app in applications.values()
        if request in app["aliases"]
    ]

    if candidates:
        return choose_application(candidates)

    return None


def launch_application(desktop_id):
    application = get_applications().get(desktop_id)

    if application is None:
        return "I'm afraid I couldn't locate that application, sir."

    if shutil.which("gtk-launch") is None or shutil.which("systemd-run") is None:
        return "I'm unable to access the application launcher at present, sir."

    try:
        if desktop_id == "com.spotify.Client":
            spotify_launcher = os.path.expanduser(
                "~/.local/bin/spotify-performance"
            )
            if not os.path.isfile(spotify_launcher) or not os.access(
                spotify_launcher, os.X_OK
            ):
                return "My Spotify performance launcher is unavailable, sir."
            launch_command = [spotify_launcher]
        else:
            launch_command = ["gtk-launch", desktop_id]

        scope_name = f"jarvis-app-launch-{os.getpid()}-{time.monotonic_ns()}"

        subprocess.Popen(
            [
                "systemd-run",
                "--user",
                "--scope",
                "--slice=app.slice",
                f"--unit={scope_name}",
                "--collect",
                *launch_command
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True
        )

        return f"Certainly. Launching {application['name']}."

    except OSError as error:
        return f"I'm afraid I couldn't launch {application['name']}: {error}"


if __name__ == "__main__":
    applications = get_applications()

    print("\nApplication lookup tests:")

    tests = [
        "firefox",
        "browser",
        "calculator",
        "godot",
        "code editor",
        "music player",
        "file manager",
        "terminal",
        "settings",
        "pdf reader",
        "archive manager",
        "screenshot tool",
        "something unknown"
    ]

    for test in tests:
        result = resolve_application(test)

        if result:
            name = applications[result]["name"]
            print(f"{test} -> {name} ({result})")
        else:
            print(f"{test} -> Not found")
