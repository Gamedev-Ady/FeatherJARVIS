import os
import socket
from pathlib import Path

runtime_dir = os.environ.get("XDG_RUNTIME_DIR")

if not runtime_dir:
    raise SystemExit("KDE runtime directory unavailable.")

socket_path = Path(runtime_dir) / "jarvis-activate.sock"

try:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(2)
        client.connect(str(socket_path))
        client.sendall(b"activate")
except (OSError, TimeoutError):
    print("JARVIS is not running or is unavailable.")
