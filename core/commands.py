import re
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

from applications import resolve_application, launch_application


def control_spotify(action):
    allowed_actions = {
        "pause": ("pause", "Pausing Spotify, sir."),
        "play": ("play", "Resuming Spotify, sir."),
        "next": ("next", "Skipping to the next track, sir."),
        "previous": ("previous", "Returning to the previous track, sir."),
    }

    if action not in allowed_actions:
        return "That Spotify action is not permitted."

    try:
        result = subprocess.run(
            ["playerctl", "-p", "spotify", allowed_actions[action][0]],
            capture_output=True,
            text=True,
            timeout=3
        )

        if result.returncode != 0:
            return "Spotify isn't currently available for playback control, sir."

        return allowed_actions[action][1]

    except (subprocess.TimeoutExpired, OSError):
        return "I couldn't communicate with Spotify, sir."


def set_spotify_option(option, value):
    allowed = {
        "shuffle": {"on": "On", "off": "Off"},
        "loop": {
            "off": "None",
            "track": "Track",
            "playlist": "Playlist"
        }
    }

    if option not in allowed or value not in allowed[option]:
        return "That Spotify setting is not permitted."

    try:
        result = subprocess.run(
            ["playerctl", "-p", "spotify", option, allowed[option][value]],
            capture_output=True,
            text=True,
            timeout=3
        )

        if result.returncode != 0:
            return "I couldn't change that Spotify setting, sir."

        if option == "shuffle":
            state = "on" if value == "on" else "off"
            return f"Shuffle is now {state}, sir."

        messages = {
            "off": "Repeat is off, sir.",
            "track": "Repeating the current track, sir.",
            "playlist": "Repeating the playlist, sir."
        }
        return messages[value]

    except (subprocess.TimeoutExpired, OSError):
        return "I couldn't communicate with Spotify, sir."


def get_spotify_option(option):
    if option not in ("shuffle", "loop"):
        return "That Spotify setting is not available."

    try:
        result = subprocess.run(
            ["playerctl", "-p", "spotify", option],
            capture_output=True,
            text=True,
            timeout=3
        )

        if result.returncode != 0:
            return "I couldn't retrieve that Spotify setting, sir."

        value = result.stdout.strip().lower()

        if option == "shuffle":
            return f"Shuffle is {'on' if value == 'on' else 'off'}, sir."

        messages = {
            "none": "Repeat is off, sir.",
            "track": "Repeat is set to the current track, sir.",
            "playlist": "Repeat is set to the playlist, sir."
        }
        return messages.get(value, "I couldn't identify the repeat setting.")

    except (subprocess.TimeoutExpired, OSError):
        return "I couldn't communicate with Spotify, sir."


def toggle_spotify_shuffle():
    try:
        result = subprocess.run(
            ["playerctl", "-p", "spotify", "shuffle"],
            capture_output=True,
            text=True,
            timeout=3
        )

        if result.returncode != 0:
            return "I couldn't retrieve the shuffle setting, sir."

        current = result.stdout.strip().lower()
        if current not in ("on", "off"):
            return "Spotify returned an unknown shuffle setting."

        return set_spotify_option(
            "shuffle", "off" if current == "on" else "on"
        )

    except (subprocess.TimeoutExpired, OSError):
        return "I couldn't communicate with Spotify, sir."


def get_spotify_track():
    try:
        result = subprocess.run(
            [
                "playerctl", "-p", "spotify",
                "metadata", "--format", "{{title}} — {{artist}}"
            ],
            capture_output=True,
            text=True,
            timeout=3
        )

        if result.returncode != 0 or not result.stdout.strip():
            return "I couldn't retrieve the currently playing track, sir."

        return f"Currently playing {result.stdout.strip()}, sir."

    except (subprocess.TimeoutExpired, OSError):
        return "I couldn't communicate with Spotify, sir."


def get_memory_status():
    memory = {}

    with open("/proc/meminfo") as file:
        for line in file:
            key, value = line.split(":", 1)
            memory[key] = int(value.strip().split()[0])

    total = memory["MemTotal"] / 1024
    available = memory["MemAvailable"] / 1024
    used = total - available

    return (
        f"You are currently using {used / 1024:.1f} "
        f"gigabytes of RAM out of {total / 1024:.1f}."
    )


def get_disk_status():
    usage = shutil.disk_usage(Path.home())

    total = usage.total / (1024 ** 3)
    used = usage.used / (1024 ** 3)
    free = usage.free / (1024 ** 3)

    return (
        f"Your home drive has {free:.1f} gigabytes free "
        f"out of {total:.1f} gigabytes. "
        f"{used:.1f} gigabytes are currently used."
    )


def get_uptime():
    with open("/proc/uptime") as file:
        uptime = float(file.read().split()[0])

    days = int(uptime // 86400)
    hours = int((uptime % 86400) // 3600)
    minutes = int((uptime % 3600) // 60)

    return days, hours, minutes


def get_uptime_status():
    days, hours, minutes = get_uptime()

    return (
        f"Your system has been running for {days} days, "
        f"{hours} hours and {minutes} minutes."
    )


def get_system_status():
    return (
        "All systems are operational. "
        + get_memory_status() + " "
        + get_uptime_status()
    )



def get_current_datetime():
    now = datetime.now().astimezone()
    return now.strftime("It is %A, %d %B %Y, %I:%M %p.")


def get_battery_status():
    power_supply = Path("/sys/class/power_supply")

    if not power_supply.exists():
        return "Battery information is unavailable."

    batteries = [
        item for item in power_supply.iterdir()
        if item.name.startswith("BAT")
    ]

    if not batteries:
        return "No battery was detected."

    battery = batteries[0]

    try:
        capacity = int((battery / "capacity").read_text().strip())
        status = (battery / "status").read_text().strip().lower()
    except (OSError, ValueError):
        return "I couldn't retrieve the battery status."

    return f"Battery is at {capacity} percent and is {status}."


def read_cpu_times():
    with open("/proc/stat") as file:
        values = file.readline().split()[1:]

    return [int(value) for value in values]


def get_cpu_status():
    first = read_cpu_times()
    time.sleep(0.25)
    second = read_cpu_times()

    idle_first = first[3] + first[4]
    idle_second = second[3] + second[4]

    total_first = sum(first)
    total_second = sum(second)

    total_delta = total_second - total_first
    idle_delta = idle_second - idle_first

    if total_delta <= 0:
        return "CPU usage is currently unavailable."

    usage = 100 * (1 - idle_delta / total_delta)

    return f"Current CPU usage is approximately {usage:.1f} percent."


def get_process_status():
    import os
    page_size = os.sysconf("SC_PAGE_SIZE")
    processes = []

    try:
        with open("/proc/self/statm") as file:
            pass

        for entry in Path("/proc").iterdir():
            if not entry.name.isdigit():
                continue

            try:
                stat = (entry / "stat").read_text()
                name = stat[stat.find("(") + 1:stat.rfind(")")]

                statm = (entry / "statm").read_text().split()
                resident_pages = int(statm[1])
                memory_mb = resident_pages * page_size / (1024 ** 2)

                processes.append((memory_mb, name))

            except (OSError, ValueError, IndexError):
                continue

    except OSError:
        return "I couldn't retrieve the running process information."

    if not processes:
        return "I couldn't find any running processes."

    processes.sort(reverse=True)

    total = len(processes)
    output = [f"There are {total} running processes. The top five by memory usage are:"]

    for memory_mb, name in processes[:5]:
        output.append(f"{name}, using {memory_mb:.1f} megabytes.")

    return " ".join(output)


def normalize_command(command):
    command = command.lower().strip()
    command = re.sub(r"[^\w\s]", "", command)
    command = re.sub(r"\s+", " ", command)

    return command


def get_application_target(command):
    command = normalize_command(command)

    prefixes = ("open ", "launch ", "start ", "run ")

    if not command.startswith(prefixes):
        return None

    target = command.split(" ", 1)[1]

    for article in ("my ", "the "):
        if target.startswith(article):
            target = target[len(article):]
            break

    return resolve_application(target)


def recognize_intent(command):
    command = normalize_command(command)

    spotify_commands = {
        "pause spotify": "spotify_pause",
        "pause music": "spotify_pause",
        "pause playback": "spotify_pause",
        "resume spotify": "spotify_play",
        "resume music": "spotify_play",
        "resume playback": "spotify_play",
        "continue music": "spotify_play",
        "continue playback": "spotify_play",
        "play spotify": "spotify_play",
        "next song": "spotify_next",
        "next track": "spotify_next",
        "skip song": "spotify_next",
        "skip track": "spotify_next",
        "previous song": "spotify_previous",
        "previous track": "spotify_previous",
        "last song": "spotify_previous",
        "go back a song": "spotify_previous",
        "what's playing": "spotify_now_playing",
        "whats playing": "spotify_now_playing",
        "what is playing": "spotify_now_playing",
        "what song is playing": "spotify_now_playing",
        "what song is this": "spotify_now_playing",
        "current song": "spotify_now_playing",
        "currently playing": "spotify_now_playing",

        "enable shuffle": "spotify_shuffle_on",
        "turn shuffle on": "spotify_shuffle_on",
        "shuffle on": "spotify_shuffle_on",
        "disable shuffle": "spotify_shuffle_off",
        "turn shuffle off": "spotify_shuffle_off",
        "shuffle off": "spotify_shuffle_off",
        "toggle shuffle": "spotify_shuffle_toggle",

        "repeat this song": "spotify_repeat_track",
        "repeat this track": "spotify_repeat_track",
        "repeat track": "spotify_repeat_track",
        "repeat current song": "spotify_repeat_track",
        "repeat playlist": "spotify_repeat_playlist",
        "loop playlist": "spotify_repeat_playlist",
        "turn repeat off": "spotify_repeat_off",
        "disable repeat": "spotify_repeat_off",
        "stop repeating": "spotify_repeat_off",
        "repeat off": "spotify_repeat_off",

        "shuffle status": "spotify_shuffle_status",
        "is shuffle on": "spotify_shuffle_status",
        "repeat status": "spotify_repeat_status",
        "what is repeat mode": "spotify_repeat_status",
    }

    if command in spotify_commands:
        return spotify_commands[command]

    if command in (
        "restart jarvis",
        "refresh",
        "refresh jarvis",
        "refresh yourself",
    ):
        return "jarvis_restart"

    if command in ("activate vision", "whats on my screen"):
        return "vision_activate"

    protocol_commands = {
        "activate study protocol": "protocol_study",
        "switch to study protocol": "protocol_study",
        "activate programming protocol": "protocol_programming",
        "switch to programming protocol": "protocol_programming",
        "activate gamedev protocol": "protocol_gamedev",
        "activate game dev protocol": "protocol_gamedev",
        "switch to gamedev protocol": "protocol_gamedev",
        "switch to game dev protocol": "protocol_gamedev",
    }
    if command in protocol_commands:
        return protocol_commands[command]

    if "alarm" in command or "remind me" in command or "wake me" in command:
        if any(word in command for word in ("cancel", "stop", "remove", "delete")):
            return "alarm_cancel"
        if any(word in command for word in ("show", "list", "what", "which")):
            return "alarm_list"
        if any(word in command for word in ("set", "create", "remind", "wake")):
            return "alarm_create"

    if "timer" in command:
        if any(word in command for word in ("cancel", "stop", "remove", "delete")):
            return "timer_cancel"
        if any(word in command for word in ("show", "list", "what", "which")):
            return "timer_list"
        if any(word in command for word in ("set", "start", "create")):
            return "timer_create"

    if any(phrase in command for phrase in (
        "suspend computer", "suspend my computer",
        "put computer to sleep", "put my computer to sleep",
        "sleep my computer"
    )):
        return "power_suspend"

    if any(phrase in command for phrase in (
        "shut down", "shutdown", "power off",
        "turn off my computer", "turn off the computer"
    )):
        return "power_shutdown"

    if any(phrase in command for phrase in (
        "restart", "reboot"
    )):
        return "power_restart"

    if any(phrase in command for phrase in (
        "log out", "logout", "sign out"
    )):
        return "power_logout"

    if get_application_target(command):
        return "application_launch"

    if any(phrase in command for phrase in [
        "current time",
        "what time is it",
        "whats the time",
        "what is the time",
        "tell me the time",
        "time now",
        "current date",
        "todays date",
        "what is the date",
        "whats the date",
        "tell me the date",
        "date today",
        "what day is it",
        "what is today"
    ]):
        return "datetime_status"

    if any(phrase in command for phrase in [
        "battery",
        "battery status",
        "battery level",
        "how much battery"
    ]):
        return "battery_status"

    if any(phrase in command for phrase in [
        "cpu usage",
        "processor usage",
        "how much cpu",
        "cpu status"
    ]):
        return "cpu_status"

    if any(phrase in command for phrase in [
        "system status",
        "system state",
        "status of my system",
        "how is my system"
    ]):
        return "system_status"

    if any(phrase in command for phrase in [
        "ram usage",
        "memory usage",
        "how much ram",
        "how much memory",
        "available memory"
    ]):
        return "memory_status"

    if any(phrase in command for phrase in [
        "disk space",
        "storage space",
        "free disk space",
        "available storage",
        "how much storage"
    ]):
        return "disk_status"

    if any(phrase in command for phrase in [
        "running processes",
        "show processes",
        "list processes",
        "process list",
        "process status",
        "top processes",
        "which applications are using the most memory"
    ]):
        return "process_status"

    if any(phrase in command for phrase in [
        "system uptime",
        "how long has my system",
        "how long has the system",
        "how long has my laptop",
        "how long has the laptop"
    ]):
        return "uptime_status"

    return "unknown"


def try_handle_filesystem_command(command, filesystem_context):
    """Handle explicitly recognized, session-scoped filesystem requests."""

    raw = command.strip()
    normalized = normalize_command(raw)

    if normalized in ("where am i", "current directory", "show current directory"):
        return filesystem_context.where_am_i()

    if normalized in ("list files", "show files", "list directory",
                      "show directory", "whats in this folder",
                      "what is in this folder", "list folders"):
        return filesystem_context.list_files()

    if normalized in ("show hidden files", "list hidden files",
                      "show hidden files and folders",
                      "list hidden files and folders"):
        return filesystem_context.list_files(include_hidden=True)

    if normalized in ("go back", "previous directory", "go to previous directory"):
        return filesystem_context.go_back()

    if normalized in ("go up", "parent directory", "go to parent directory"):
        return filesystem_context.go_up()

    # Reveal a numbered result from the most recent search.
    number_words = {
        "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
        "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
        "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
        "fifteen": 15, "sixteen": 16, "seventeen": 17,
        "eighteen": 18, "nineteen": 19, "twenty": 20
    }

    match = re.fullmatch(
        r"(?:open|show|reveal)(?: result)?\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty)(?:\s+in dolphin)?",
        normalized
    )
    if match:
        spoken_number = match.group(1)
        index = int(spoken_number) if spoken_number.isdigit() else number_words[spoken_number]
        return filesystem_context.reveal_file(index)

    # A unique search result can be revealed without a number.
    if normalized in ("open that file", "reveal it", "show it in dolphin"):
        if len(filesystem_context.last_results) == 1:
            return filesystem_context.reveal_file(1)
        if len(filesystem_context.last_results) > 1:
            return "There are multiple results. Please specify a result number."
        return "There are no recent search results to open."

    # Preserve filename punctuation such as dots in jarvis.py.
    for prefix in ("find ", "search for "):
        if raw.lower().startswith(prefix):
            query = raw[len(prefix):].strip()
            include_hidden = False

            if query.lower().startswith("hidden file "):
                query = query[len("hidden file "):].strip()
                include_hidden = True
            elif query.lower().startswith("hidden files named "):
                query = query[len("hidden files named "):].strip()
                include_hidden = True

            if query:
                return filesystem_context.find_files(
                    query,
                    include_hidden=include_hidden
                )
            return "Please tell me which file to find."

    # Navigation supports relative paths and common directory names.
    destination = None
    include_hidden = False

    for prefix in ("navigate to ", "go to "):
        if raw.lower().startswith(prefix):
            destination = raw[len(prefix):].strip()
            break

    if destination:
        if destination.lower().startswith("hidden "):
            destination = destination[len("hidden "):].strip()
            include_hidden = True

        return filesystem_context.navigate(
            destination,
            include_hidden=include_hidden
        )

    return None


def try_handle_local_command(command, filesystem_context=None):
    from memory import handle_memory_command

    memory_response = handle_memory_command(command)
    if memory_response is not None:
        return memory_response

    if filesystem_context is not None:
        filesystem_response = try_handle_filesystem_command(
            command, filesystem_context
        )
        if filesystem_response is not None:
            return filesystem_response

    intent = recognize_intent(command)

    spotify_actions = {
        "spotify_pause": "pause",
        "spotify_play": "play",
        "spotify_next": "next",
        "spotify_previous": "previous",
    }

    if intent in spotify_actions:
        return control_spotify(spotify_actions[intent])

    if intent == "spotify_now_playing":
        return get_spotify_track()

    spotify_settings = {
        "spotify_shuffle_on": ("shuffle", "on"),
        "spotify_shuffle_off": ("shuffle", "off"),
        "spotify_repeat_track": ("loop", "track"),
        "spotify_repeat_playlist": ("loop", "playlist"),
        "spotify_repeat_off": ("loop", "off"),
    }

    if intent in spotify_settings:
        option, value = spotify_settings[intent]
        return set_spotify_option(option, value)

    if intent == "spotify_shuffle_toggle":
        return toggle_spotify_shuffle()

    if intent == "spotify_shuffle_status":
        return get_spotify_option("shuffle")

    if intent == "spotify_repeat_status":
        return get_spotify_option("loop")

    if intent == "jarvis_restart":
        return "Restarting JARVIS now, sir."

    if intent == "vision_activate":
        try:
            from vision import run_vision_workflow
            return run_vision_workflow()
        except Exception:
            return "Vision encountered an unexpected error. No further action was taken."

    protocol_intents = {
        "protocol_study": "Study",
        "protocol_programming": "Programming",
        "protocol_gamedev": "GameDev",
    }
    if intent in protocol_intents:
        from protocols import activate_protocol
        protocol = protocol_intents[intent]
        try:
            return activate_protocol(protocol)
        except Exception as error:
            print(f"[JARVIS] Could not activate {protocol} Protocol: {error}")
            return f"I couldn't activate {protocol} Protocol, sir. The previous protocol remains active."

    power_actions = {
        "power_suspend": "suspend",
        "power_shutdown": "shutdown",
        "power_restart": "restart",
        "power_logout": "logout"
    }

    if intent in power_actions:
        from power import perform_power_action
        return perform_power_action(power_actions[intent])

    if intent == "datetime_status":
        return get_current_datetime()

    if intent == "battery_status":
        return get_battery_status()

    if intent == "cpu_status":
        return get_cpu_status()

    if intent == "system_status":
        return get_system_status()

    if intent == "memory_status":
        return get_memory_status()

    if intent == "disk_status":
        return get_disk_status()

    if intent == "uptime_status":
        return get_uptime_status()

    if intent == "process_status":
        return get_process_status()

    if intent == "alarm_create":
        from kclock import create_alarm
        return create_alarm(command)

    if intent == "alarm_list":
        from kclock import list_alarms
        return list_alarms()

    if intent == "alarm_cancel":
        from kclock import cancel_alarm
        return cancel_alarm(command)

    if intent == "timer_create":
        from kclock import create_timer
        return create_timer(command)

    if intent == "timer_list":
        from kclock import list_timers
        return list_timers()

    if intent == "timer_cancel":
        from kclock import cancel_timer
        return cancel_timer()

    if intent == "application_launch":
        application = get_application_target(command)
        return launch_application(application)

    return None


def handle_command(command):
    response = try_handle_local_command(command)

    if response is not None:
        return response

    return "I'm afraid I didn't recognize that command, sir."


if __name__ == "__main__":
    tests = [
        "What is my system status?",
        "How much RAM am I using?",
        "How much disk space do I have?",
        "How long has my laptop been running?",
        "Open Firefox",
        "Launch my browser",
        "Open the file manager",
        "Start Konsole",
        "Open system settings",
        "Explain quantum computing",
        "Open an unknown application"
    ]

    for command in tests:
        print(f"\nInput: {command}")
        print(f"Intent: {recognize_intent(command)}")

        if recognize_intent(command) != "application_launch":
            print(f"Response: {try_handle_local_command(command)}")
        else:
            print("Application launch test skipped.")
