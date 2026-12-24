import re
import subprocess
import uuid


SERVICE = "org.kde.kclockd"
TIMER_PATH = "/Timers"
TIMER_INTERFACE = "org.kde.kclock.TimerModel"


def _busctl(*args):
    result = subprocess.run(
        ["busctl", "--user", *args],
        capture_output=True,
        text=True,
        timeout=5
    )

    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(detail or "Unknown D-Bus error")

    return result.stdout.strip()


def _timer_ids():
    output = _busctl(
        "call", SERVICE, TIMER_PATH, TIMER_INTERFACE, "timers"
    )
    return re.findall(r'"([0-9a-fA-F]{32})"', output)


def _timer_property(timer_id, property_name):
    return _busctl(
        "get-property",
        SERVICE,
        f"{TIMER_PATH}/{timer_id}",
        "org.kde.kclock.Timer",
        property_name
    )


def _parse_duration(command):
    match = re.search(
        r"\b(\d+)\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?)\b",
        command.lower()
    )

    if not match:
        return None

    amount = int(match.group(1))
    unit = match.group(2)

    multiplier = (
        3600 if unit.startswith(("hour", "hr"))
        else 60 if unit.startswith(("minute", "min"))
        else 1
    )

    seconds = amount * multiplier

    if not 1 <= seconds <= 604800:
        return None

    return seconds


def create_timer(command):
    seconds = _parse_duration(command)

    if seconds is None:
        return "Please specify a timer duration, such as 5 minutes or 30 seconds. Maximum duration is 7 days."

    try:
        before = set(_timer_ids())

        # commandTimeout is deliberately empty: JARVIS never
        # allows KClock timers to execute commands.
        _busctl(
            "call", SERVICE, TIMER_PATH, TIMER_INTERFACE,
            "addTimer", "isbsb",
            str(seconds), "JARVIS Timer", "false", "", "true"
        )

        after = set(_timer_ids())
        created = after - before

        if not created:
            return "KClock accepted the timer request, but I couldn't verify the new timer."

        return f"Timer set for {seconds} seconds."

    except (subprocess.SubprocessError, OSError) as error:
        return f"I couldn't create the timer in KClock: {error}"


def list_timers():
    try:
        timer_ids = _timer_ids()

        if not timer_ids:
            return "You don't have any timers in KClock."

        descriptions = []

        for timer_id in timer_ids:
            label = _timer_property(timer_id, "label").split('"', 1)[-1].rsplit('"', 1)[0]
            length = int(_timer_property(timer_id, "length").split()[-1])
            completion_time = int(
                _timer_property(timer_id, "timeCompleted").split()[-1]
            )
            running = _timer_property(timer_id, "running").endswith("true")
            ringing = _timer_property(timer_id, "ringing").endswith("true")

            import time
            remaining = max(0, completion_time - int(time.time()))

            if ringing:
                state = "ringing"
            elif running:
                state = f"{remaining} seconds remaining"
            else:
                state = "paused"

            descriptions.append(f"{label}: {state}")

        return "Your KClock timers: " + "; ".join(descriptions)

    except (subprocess.SubprocessError, OSError, ValueError, IndexError) as error:
        return f"I couldn't read your KClock timers: {error}"


def cancel_timer():
    try:
        timer_ids = _timer_ids()

        if not timer_ids:
            return "There are no timers to cancel."

        if len(timer_ids) > 1:
            return (
                f"You have {len(timer_ids)} timers. "
                "Please open KClock and choose which one to remove."
            )

        timer_uuid = str(uuid.UUID(hex=timer_ids[0]))

        _busctl(
            "call", SERVICE, TIMER_PATH, TIMER_INTERFACE,
            "removeTimer", "s", "{" + timer_uuid + "}"
        )

        return "Your timer has been cancelled."

    except (subprocess.SubprocessError, OSError, ValueError) as error:
        return f"I couldn't cancel the KClock timer: {error}"


# ---------------------------------------------------------------------
# KClock named alarms
# ---------------------------------------------------------------------

from datetime import datetime
import json


ALARM_PATH = "/Alarms"
ALARM_INTERFACE = "org.kde.kclock.AlarmModel"
ALARM_SOUND = "/usr/share/sounds/ocean/stereo/alarm-clock-elapsed.oga"


def _alarm_ids():
    output = _busctl("tree", SERVICE)
    return sorted(set(re.findall(
        r"/Alarms/([0-9a-fA-F]{32})", output
    )))


def _alarm_property(alarm_id, property_name):
    return _busctl(
        "get-property",
        SERVICE,
        f"{ALARM_PATH}/{alarm_id}",
        "org.kde.kclock.Alarm",
        property_name
    )


def _property_string(value):
    match = re.search(r'"((?:[^"\\]|\\.)*)"', value)
    if not match:
        return ""
    return json.loads('"' + match.group(1) + '"')


def _alarm_time(command):
    match = re.search(
        r"\b(1[0-2]|0?[1-9])(?::([0-5]\d))?\s*"
        r"(am|pm|a\.m\.|p\.m\.|a\.?m\.?|p\.?m\.?)\b"
        r"|\b([01]?\d|2[0-3]):([0-5]\d)\b",
        command.lower()
    )

    if not match:
        return None

    if match.group(3):
        hour = int(match.group(1))
        minute = int(match.group(2) or 0)
        meridiem = match.group(3).replace(".", "")

        if meridiem == "am":
            hour = 0 if hour == 12 else hour
        else:
            hour = 12 if hour == 12 else hour + 12
    else:
        hour = int(match.group(4))
        minute = int(match.group(5))

    return hour, minute

def _alarm_days(command):
    command = command.lower()

    if re.search(r"\bweekdays?\b", command):
        return 31

    if re.search(r"\bweekends?\b", command):
        return 96

    weekdays = {
        "monday": 1,
        "tuesday": 2,
        "wednesday": 4,
        "thursday": 8,
        "friday": 16,
        "saturday": 32,
        "sunday": 64,
    }

    mask = 0
    for day, value in weekdays.items():
        if re.search(r"\b" + day + r"\b", command):
            mask |= value

    return mask


def _alarm_label(command):
    label = command.strip()

    # "Remind me to study at 6 PM" -> "study"
    reminder = re.match(r"^(?:please\s+)?remind me to\s+(.+)$", label, re.I)

    if reminder:
        label = reminder.group(1)
    else:
        # Extract an optional name before the word "alarm".
        alarm = re.match(
            r"^(?:please\s+)?(?:set|create)\s+(?:a|an)\s+(.+?)\s+alarm\b",
            label,
            re.I
        )

        if alarm:
            candidate = alarm.group(1).strip()
            if candidate.lower() not in {
                "weekday", "weekdays", "weekend", "weekends",
                "daily", "repeating", "recurring"
            }:
                label = candidate
            else:
                label = ""
        elif re.match(
            r"^(?:please\s+)?(?:set|create)\s+(?:a|an)\s+alarm\b",
            label,
            re.I
        ):
            label = "Alarm"
        else:
            label = re.sub(
                r"^(?:please\s+)?(?:wake me(?: up)?|set|create)\s+",
                "",
                label,
                flags=re.I
            )

    label = re.sub(
        r"\b(?:at\s+)?(?:1[0-2]|0?[1-9])"
        r"(?::[0-5]\d)?\s*(?:am|pm)\b"
        r"|\b(?:[01]?\d|2[0-3]):[0-5]\d\b",
        "",
        label,
        flags=re.I
    )

    label = re.sub(
        r"\b(?:every\s+)?(?:weekdays?|weekends?|"
        r"monday|tuesday|wednesday|thursday|friday|"
        r"saturday|sunday)\b",
        "",
        label,
        flags=re.I
    )

    label = re.sub(r"\b(?:on|at|for|every)\b", "", label, flags=re.I)
    label = re.sub(r"\s+", " ", label).strip(" .,!?")

    return label[:60] or "Alarm"

def create_alarm(command):
    parsed_time = _alarm_time(command)

    if parsed_time is None:
        return "Please specify an alarm time, such as 7 AM or 6:30 PM."

    hour, minute = parsed_time
    days = _alarm_days(command)
    label = _alarm_label(command)

    try:
        before = set(_alarm_ids())

        _busctl(
            "call", SERVICE, ALARM_PATH, ALARM_INTERFACE,
            "addAlarm", "siiisii",
            label,
            str(hour),
            str(minute),
            str(days),
            ALARM_SOUND,
            "5",
            "5"
        )

        created = set(_alarm_ids()) - before

        if not created:
            return "KClock received the alarm request, but I couldn't verify its creation."

        time_text = datetime.strptime(
            f"{hour}:{minute}", "%H:%M"
        ).strftime("%I:%M %p").lstrip("0")

        if days == 31:
            repeat = " on weekdays"
        elif days == 96:
            repeat = " on weekends"
        elif days:
            repeat = " on selected days"
        else:
            repeat = ""

        return f"Alarm '{label}' set for {time_text}{repeat}."

    except (subprocess.SubprocessError, OSError, RuntimeError) as error:
        return f"I couldn't create the KClock alarm: {error}"


def list_alarms():
    try:
        alarm_ids = _alarm_ids()

        if not alarm_ids:
            return "You don't have any alarms in KClock."

        descriptions = []

        for alarm_id in alarm_ids:
            name = _property_string(
                _alarm_property(alarm_id, "name")
            )
            hour = int(_alarm_property(alarm_id, "hours").split()[-1])
            minute = int(_alarm_property(alarm_id, "minutes").split()[-1])
            days = int(_alarm_property(alarm_id, "daysOfWeek").split()[-1])
            enabled = _alarm_property(alarm_id, "enabled").endswith("true")

            time_text = datetime.strptime(
                f"{hour}:{minute}", "%H:%M"
            ).strftime("%I:%M %p").lstrip("0")

            repeat = ""
            if days == 31:
                repeat = ", weekdays"
            elif days == 96:
                repeat = ", weekends"
            elif days:
                repeat = ", recurring"

            state = "enabled" if enabled else "disabled"
            descriptions.append(
                f"{name} at {time_text}{repeat} ({state})"
            )

        return "Your KClock alarms: " + "; ".join(descriptions)

    except (subprocess.SubprocessError, OSError, RuntimeError,
            ValueError, IndexError) as error:
        return f"I couldn't read your KClock alarms: {error}"


def cancel_alarm(command):
    try:
        alarm_ids = _alarm_ids()

        if not alarm_ids:
            return "There are no alarms to cancel."

        requested = re.sub(
            r"^(please\s+)?(cancel|stop|remove|delete)\s+",
            "",
            command.strip(),
            flags=re.IGNORECASE
        )
        requested = re.sub(r"^my\s+", "", requested, flags=re.IGNORECASE)
        requested = re.sub(
            r"\s+(?:alarm|reminder)$",
            "",
            requested,
            flags=re.IGNORECASE
        ).strip(" .!?")
        if requested.lower() in {"alarm", "reminder"}:
            requested = ""

        matches = []

        if requested:
            for alarm_id in alarm_ids:
                name = _property_string(
                    _alarm_property(alarm_id, "name")
                )
                if requested.lower() in name.lower():
                    matches.append(alarm_id)
        elif len(alarm_ids) == 1:
            matches = alarm_ids

        if len(matches) != 1:
            return (
                "I couldn't identify one specific alarm. "
                "Please say its name, or check your alarms in KClock."
            )

        alarm_uuid = str(uuid.UUID(hex=matches[0]))

        _busctl(
            "call", SERVICE, ALARM_PATH, ALARM_INTERFACE,
            "removeAlarm", "s", "{" + alarm_uuid + "}"
        )

        return "The alarm has been cancelled."

    except (subprocess.SubprocessError, OSError, RuntimeError,
            ValueError) as error:
        return f"I couldn't cancel the KClock alarm: {error}"
