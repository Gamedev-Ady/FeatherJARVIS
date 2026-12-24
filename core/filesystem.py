import os
import shutil
import subprocess
from pathlib import Path


class FilesystemContext:
    """Session-scoped, read-only filesystem navigation."""

    def __init__(self):
        self.home = Path.home().resolve()
        self.current = (self.home / "JARVIS").resolve()

        if not self.current.is_dir():
            self.current = self.home

        self.history = []
        self.last_results = []

        self.protected = {
            ".ssh",
            ".gnupg",
            ".aws",
            ".azure",
            ".kube",
            ".pki",
        }

    def is_allowed(self, path):
        try:
            resolved = path.resolve(strict=True)
            resolved.relative_to(self.home)
        except (OSError, ValueError):
            return False

        relative = resolved.relative_to(self.home)

        if any(part in self.protected for part in relative.parts):
            return False

        return True

    def navigate(self, destination, include_hidden=False):
        destination = destination.strip()

        if not destination:
            return "Please specify a directory."

        target = Path(destination).expanduser()

        if not target.is_absolute():
            target = self.current / target

        # Allow common home-directory shortcuts such as "downloads".
        if not target.exists() and not Path(destination).expanduser().is_absolute():
            home_matches = [
                item for item in self.home.iterdir()
                if item.name.casefold() == destination.casefold()
                and item.is_dir()
            ]
            if len(home_matches) == 1:
                target = home_matches[0]

        # Match directory capitalization on case-sensitive filesystems.
        if not target.exists() and target.parent.is_dir():
            matches = [
                item for item in target.parent.iterdir()
                if item.name.casefold() == target.name.casefold()
            ]
            if len(matches) == 1:
                target = matches[0]

        try:
            target = target.resolve(strict=True)
        except (OSError, RuntimeError):
            return "I couldn't find that directory."

        if not target.is_dir():
            return "That location is not a directory."

        if not self.is_allowed(target):
            return "Access to that location is not permitted."

        relative = target.relative_to(self.home)

        if not include_hidden and any(
            part.startswith(".") for part in relative.parts
        ):
            return "Hidden directories require explicit permission."

        if target != self.current:
            self.history.append(self.current)
            self.current = target

        return f"Current directory is {self.current}."

    def go_back(self):
        while self.history:
            target = self.history.pop()

            if self.is_allowed(target) and target.is_dir():
                self.current = target
                return f"Returned to {self.current}."

        return "There is no previous directory."

    def go_up(self):
        if self.current == self.home:
            return "You're already at the permitted directory boundary."

        return self.navigate(str(self.current.parent))

    def where_am_i(self):
        return f"You're currently in {self.current}."

    def list_files(self, include_hidden=False):
        try:
            entries = sorted(
                self.current.iterdir(),
                key=lambda item: (not item.is_dir(), item.name.lower())
            )
        except OSError:
            return "I couldn't list this directory."

        visible = []

        for item in entries:
            if not include_hidden and item.name.startswith("."):
                continue

            if not self.is_allowed(item):
                continue

            suffix = "/" if item.is_dir() else ""
            visible.append(item.name + suffix)

        if not visible:
            return "This directory contains no accessible visible files."

        return "Contents:\n" + "\n".join(visible[:50])

    def find_files(self, name, include_hidden=False):
        name = name.strip().lower()

        if not name:
            return "Please tell me which file to find."

        results = []
        scanned = 0
        scan_limit = 10000

        for root, directories, files in os.walk(
            self.current,
            followlinks=False
        ):
            root_path = Path(root)

            directories[:] = [
                directory for directory in directories
                if (include_hidden or not directory.startswith("."))
                and self.is_allowed(root_path / directory)
            ]

            for filename in files:
                scanned += 1

                if scanned > scan_limit:
                    break

                if not include_hidden and filename.startswith("."):
                    continue

                candidate = root_path / filename

                if name in filename.lower() and self.is_allowed(candidate):
                    results.append(candidate)

            if scanned > scan_limit:
                break

        def result_priority(path):
            filename = path.name.lower()
            exact_match = filename == name
            backup = (
                "backup" in path.parts
                or "backups" in path.parts
                or filename.endswith((".bak", ".backup"))
            )

            return (
                not exact_match,
                backup,
                len(path.parts),
                str(path).lower()
            )

        results.sort(key=result_priority)
        self.last_results = results[:20]

        if not results:
            return f"I couldn't find a matching file named {name}."

        if len(results) == 1:
            return (
                f"I found {results[0].name} at {results[0]}. "
                "You can ask me to reveal it in Dolphin."
            )

        output = ["I found multiple matches:"]

        displayed_results = self.last_results[:8]

        for index, result in enumerate(displayed_results, 1):
            output.append(f"{index}. {result}")

        if len(self.last_results) > len(displayed_results):
            output.append("Showing the first 8 matches.")

        output.append(
            "Tell me which result number you'd like to open in Dolphin."
        )

        if scanned > scan_limit:
            output.append("The search stopped after reaching its scan limit.")

        return "\n".join(output)


    def reveal_file(self, index=1):
        if not self.last_results:
            return "I don't have any recent search results."

        if not 1 <= index <= len(self.last_results):
            return "That result number is not available."

        target = self.last_results[index - 1]

        if not self.is_allowed(target):
            return "Access to that file is not permitted."

        dolphin = shutil.which("dolphin")

        if dolphin is None:
            return "I couldn't locate Dolphin on your system."

        try:
            subprocess.Popen(
                [dolphin, "--select", str(target)],
                start_new_session=True
            )
        except OSError:
            return "I couldn't open Dolphin."

        return f"Opening {target.name} in Dolphin."
