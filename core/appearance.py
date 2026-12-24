"""Local KDE appearance management for JARVIS protocols."""

import subprocess
from pathlib import Path


PROFILES = {
    "Study": {
        "scheme": "JARVIS-Study",
        "accent": "0,63,138",
    },
    "Programming": {
        "scheme": "JARVIS-Programming",
        "accent": "170,0,0",
    },
    "GameDev": {
        "scheme": "JARVIS-GameDev",
        "accent": "0,107,53",
    },
}
def _find_protocol_wallpaper(protocol):
    folder = Path.home() / "Pictures" / "JARVIS" / "Wallpapers"
    for extension in (".png", ".jpg", ".jpeg", ".webp"):
        image = folder / f"{protocol.lower()}{extension}"
        if image.is_file():
            return image
    return None


def _run_kde_command(command):
    """Run a KDE command and report failures."""
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(
            f"{command[0]} failed: {detail or 'unknown error'}"
        )
    return result.stdout.strip()


def _read_kde_setting(group, key):
    missing = "__JARVIS_SETTING_MISSING__"
    value = _run_kde_command([
        "kreadconfig6",
        "--file", str(Path.home() / ".config" / "kdeglobals"),
        "--group", group,
        "--key", key,
        "--default", missing,
    ])
    return None if value == missing else value


def _write_kde_setting(group, key, value):
    command = [
        "kwriteconfig6",
        "--file", str(Path.home() / ".config" / "kdeglobals"),
        "--group", group,
        "--key", key,
    ]
    if value is None:
        command.append("--delete")
    else:
        command.append(value)
    _run_kde_command(command)


def _read_config_setting(file, groups, key):
    missing = "__JARVIS_SETTING_MISSING__"
    command = ["kreadconfig6", "--file", str(file)]
    for group in groups:
        command.extend(["--group", group])
    command.extend(["--key", key, "--default", missing])
    value = _run_kde_command(command)
    return None if value == missing else value


def _write_config_setting(file, groups, key, value):
    command = ["kwriteconfig6", "--file", str(file)]
    for group in groups:
        command.extend(["--group", group])
    command.extend(["--key", key])

    if value is None:
        command.append("--delete")
    else:
        command.append(value)

    _run_kde_command(command)


def _capture_wallpaper_state():
    home = Path.home()
    desktop_file = home / ".config" / "plasma-org.kde.plasma.desktop-appletsrc"
    lock_file = home / ".config" / "kscreenlockerrc"

    desktop_groups = [
        "Containments", "55", "Wallpaper", "org.kde.image", "General"
    ]
    lock_groups = ["Greeter", "Wallpaper", "org.kde.image", "General"]

    return {
        "desktop_file": desktop_file,
        "desktop_groups": desktop_groups,
        "desktop_image": _read_config_setting(
            desktop_file, desktop_groups, "Image"
        ),
        "lock_file": lock_file,
        "lock_groups": lock_groups,
        "lock_image": _read_config_setting(
            lock_file, lock_groups, "Image"
        ),
        "lock_preview": _read_config_setting(
            lock_file, lock_groups, "PreviewImage"
        ),
    }


def _restore_wallpaper_state(state):
    errors = []

    try:
        previous = state["desktop_image"]
        if previous:
            _run_kde_command([
                "plasma-apply-wallpaperimage", previous
            ])
        else:
            _write_config_setting(
                state["desktop_file"],
                state["desktop_groups"],
                "Image",
                None,
            )
    except Exception as error:
        errors.append(f"desktop wallpaper: {error}")

    for key, state_key in (
        ("Image", "lock_image"),
        ("PreviewImage", "lock_preview"),
    ):
        try:
            _write_config_setting(
                state["lock_file"],
                state["lock_groups"],
                key,
                state[state_key],
            )
        except Exception as error:
            errors.append(f"lock-screen {key}: {error}")

    if errors:
        raise RuntimeError("; ".join(errors))


def _apply_protocol_wallpaper(protocol):
    image = _find_protocol_wallpaper(protocol)

    if image is None:
        print(f"[JARVIS] No {protocol} wallpaper found; keeping current wallpaper.")
        return None

    state = _capture_wallpaper_state()

    _run_kde_command([
        "plasma-apply-wallpaperimage", str(image)
    ])

    lock_groups = ["Greeter", "Wallpaper", "org.kde.image", "General"]
    lock_file = Path.home() / ".config" / "kscreenlockerrc"

    for key in ("Image", "PreviewImage"):
        _write_config_setting(lock_file, lock_groups, key, str(image))

    print(f"[JARVIS] Applied {protocol} wallpaper.")
    return state


def apply_protocol_appearance(protocol):
    """Apply a protocol appearance with rollback if activation fails."""
    profile = PROFILES.get(protocol)
    if profile is None:
        raise ValueError(f"Unknown JARVIS protocol: {protocol}")

    scheme = profile["scheme"]
    accent = profile["accent"]

    previous_scheme = _read_kde_setting("General", "ColorScheme")
    previous_accent = _read_kde_setting("General", "AccentColor")

    if not previous_scheme:
        raise RuntimeError("Could not determine the current KDE color scheme.")

    wallpaper_state = None
    wallpaper_image = _find_protocol_wallpaper(protocol)

    if wallpaper_image is not None:
        wallpaper_state = _capture_wallpaper_state()

    try:
        if previous_scheme == scheme:
            _run_kde_command(["plasma-apply-colorscheme", "BreezeDark"])

        _write_kde_setting("General", "AccentColor", accent)
        _run_kde_command(["plasma-apply-colorscheme", scheme])

        _apply_protocol_wallpaper(protocol)

    except Exception as activation_error:
        rollback_errors = []

        try:
            _run_kde_command([
                "plasma-apply-colorscheme", previous_scheme
            ])
        except Exception as error:
            rollback_errors.append(f"color scheme: {error}")

        try:
            _write_kde_setting(
                "General", "AccentColor", previous_accent
            )
        except Exception as error:
            rollback_errors.append(f"accent color: {error}")

        if wallpaper_state is not None:
            try:
                _restore_wallpaper_state(wallpaper_state)
            except Exception as error:
                rollback_errors.append(f"wallpaper: {error}")

        if rollback_errors:
            raise RuntimeError(
                f"Appearance activation failed: {activation_error}. "
                f"Rollback incomplete: {'; '.join(rollback_errors)}"
            ) from activation_error

        raise RuntimeError(
            f"Appearance activation failed; previous appearance restored: "
            f"{activation_error}"
        ) from activation_error

    print(f"[JARVIS] Applied {protocol} appearance.")
    return True
