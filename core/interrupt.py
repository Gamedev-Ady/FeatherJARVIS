import os
import socket
from pathlib import Path

runtime_dir = os.environ.get("XDG_RUNTIME_DIR")

if not runtime_dir:
    raise SystemExit(0)

socket_path = Path(runtime_dir) / "jarvis-interrupt.sock"

try:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(1)
        client.connect(str(socket_path))
        client.sendall(b"interrupt")
except (OSError, TimeoutError):
    pass
