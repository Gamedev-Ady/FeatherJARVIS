import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_FILE = PROJECT_ROOT / "config" / ".env"


def load_configuration():
    if not CONFIG_FILE.is_file():
        return

    try:
        with CONFIG_FILE.open("r", encoding="utf-8") as file:
            for line in file:
                line = line.strip()

                if not line or line.startswith("#") or "=" not in line:
                    continue

                key, value = line.split("=", 1)

                key = key.strip()
                value = value.strip().strip("\"'")

                if key and key not in os.environ:
                    os.environ[key] = value

    except OSError as error:
        print(f"[JARVIS CONFIG] Could not read configuration: {error}")


def get_setting(name, default=None):
    return os.getenv(name, default)
