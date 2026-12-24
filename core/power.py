import subprocess


ACTIONS = {
    "suspend": {
        "label": "suspend this computer",
        "command": [
            "busctl", "--system", "call",
            "org.freedesktop.login1",
            "/org/freedesktop/login1",
            "org.freedesktop.login1.Manager",
            "Suspend", "b", "false"
        ]
    },
    "shutdown": {
        "label": "shut down this computer",
        "command": [
            "busctl", "--user", "call",
            "org.kde.Shutdown",
            "/Shutdown",
            "org.kde.Shutdown",
            "logoutAndShutdown"
        ]
    },
    "restart": {
        "label": "restart this computer",
        "command": [
            "busctl", "--user", "call",
            "org.kde.Shutdown",
            "/Shutdown",
            "org.kde.Shutdown",
            "logoutAndReboot"
        ]
    },
    "logout": {
        "label": "log out of this session",
        "command": [
            "busctl", "--user", "call",
            "org.kde.Shutdown",
            "/Shutdown",
            "org.kde.Shutdown",
            "logout"
        ]
    }
}


def perform_power_action(action):
    if action not in ACTIONS:
        return "That power action is not permitted."

    details = ACTIONS[action]

    try:
        confirmation = subprocess.run(
            [
                "kdialog",
                "--title", "JARVIS",
                "--yes-label", "Yes",
                "--no-label", "No",
                "--yesno",
                f"Are you sure you want to {details['label']}?"
            ],
            capture_output=True,
            text=True,
            timeout=120
        )
    except (OSError, subprocess.TimeoutExpired):
        return "I couldn't display the confirmation dialog. Nothing was changed."

    if confirmation.returncode != 0:
        return "Cancelled. No changes were made."

    try:
        result = subprocess.run(
            details["command"],
            capture_output=True,
            text=True,
            timeout=15
        )
    except (OSError, subprocess.TimeoutExpired):
        return "The power request could not be completed."

    if result.returncode != 0:
        return "The system rejected the power request. Nothing was executed."

    return f"Confirmed. {details['label'].capitalize()} request sent."
