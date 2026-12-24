import os
import re
import sys
import subprocess
import threading
from pathlib import Path


RUNTIME_DIR = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"))
LATEST_RESPONSE = RUNTIME_DIR / "jarvis-last-response.md"

LONG_CHAR_LIMIT = 350
LONG_LINE_LIMIT = 7

_save_lock = threading.Lock()


def save_latest(response):
    with _save_lock:
        fd = os.open(
            str(LATEST_RESPONSE),
            os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
            0o600
        )
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write(response)


def is_long_response(response):
    return (
        "```" in response
        or len(response) > LONG_CHAR_LIMIT
        or len(response.splitlines()) >= LONG_LINE_LIMIT
    )


def show_short_response(response):
    try:
        result = subprocess.run(
            [
                "notify-send",
                "--print-id",
                "--expire-time=600000",
                "--app-name=JARVIS",
                "JARVIS",
                response
            ],
            capture_output=True,
            text=True,
            timeout=3
        )

        if result.returncode == 0:
            return result.stdout.strip()

    except Exception as error:
        print(f"[JARVIS Display] Notification unavailable: {error}")

    return None


def show_long_response():
    try:
        subprocess.Popen(
            [
                sys.executable,
                str(Path(__file__).resolve()),
                "--latest"
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True
        )
    except Exception as error:
        print(f"[JARVIS Display] Viewer unavailable: {error}")


def prepare_response(response):
    if not response or not response.strip():
        return None

    try:
        save_latest(response)

        if is_long_response(response):
            show_long_response()
            return None

        return show_short_response(response)

    except Exception as error:
        print(f"[JARVIS Display] Display error: {error}")
        return None


def _close_notification(notification_id):
    try:
        result = subprocess.run(
            [
                "busctl", "--user", "call",
                "org.freedesktop.Notifications",
                "/org/freedesktop/Notifications",
                "org.freedesktop.Notifications",
                "CloseNotification",
                "u", str(int(notification_id))
            ],
            capture_output=True,
            text=True,
            timeout=3
        )

        if result.returncode != 0:
            print(f"[JARVIS Display] Notification close failed: {result.stderr.strip()}")

    except Exception as error:
        print(f"[JARVIS Display] Notification close error: {error}")


def finish_response(notification_id):
    if not notification_id:
        return

    timer = threading.Timer(
        5.0,
        _close_notification,
        args=(notification_id,)
    )
    timer.daemon = True
    timer.start()


def open_viewer():
    import tkinter as tk
    from tkinter import ttk

    if not LATEST_RESPONSE.exists():
        return

    try:
        content = LATEST_RESPONSE.read_text(encoding="utf-8")
    except Exception:
        return

    root = tk.Tk()
    root.title("JARVIS - Latest Response")
    root.geometry("820x620")
    root.minsize(480, 320)

    # JARVIS dark theme
    root.configure(bg="#202124")
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure("TFrame", background="#202124")
    style.configure(
        "Vertical.TScrollbar",
        background="#34373b",
        troughcolor="#202124",
        bordercolor="#202124",
        arrowcolor="#e8eaed"
    )

    frame = ttk.Frame(root, padding=10)
    frame.pack(fill="both", expand=True)

    scrollbar = ttk.Scrollbar(frame)
    scrollbar.pack(side="right", fill="y")

    output = tk.Text(
        frame,
        wrap="word",
        undo=False,
        font=("Sans", 11),
        padx=12,
        pady=10,
        spacing1=3,
        spacing3=5,
        yscrollcommand=scrollbar.set,
        background="#17191c",
        foreground="#e8eaed",
        insertbackground="#ffffff",
        selectbackground="#526b91",
        selectforeground="#ffffff",
        borderwidth=0
    )
    output.pack(side="left", fill="both", expand=True)
    scrollbar.config(command=output.yview)

    output.tag_configure(
        "heading",
        font=("Sans", 16, "bold"),
        spacing1=12,
        spacing3=8,
        foreground="#8ab4f8"
    )
    output.tag_configure(
        "subheading",
        font=("Sans", 13, "bold"),
        spacing1=9,
        spacing3=5,
        foreground="#c6a7f7"
    )
    output.tag_configure("bold", font=("Sans", 11, "bold"), foreground="#ffffff")
    output.tag_configure("italic", font=("Sans", 11, "italic"), foreground="#c7c7c7")
    output.tag_configure(
        "code",
        font=("Monospace", 10),
        lmargin1=12,
        lmargin2=12,
        foreground="#d7dae0",
        background="#282c34"
    )

    inline_pattern = re.compile(
        r"(\*\*.*?\*\*|(?<!\*)\*[^*]+\*(?!\*)|`[^`]+`)"
    )

    def insert_inline(line, base_tag=None):
        position = 0

        for match in inline_pattern.finditer(line):
            if match.start() > position:
                tags = (base_tag,) if base_tag else ()
                output.insert("end", line[position:match.start()], tags)

            token = match.group()

            if token.startswith("**"):
                output.insert("end", token[2:-2], "bold")
            elif token.startswith("`"):
                output.insert("end", token[1:-1], "code")
            else:
                output.insert("end", token[1:-1], "italic")

            position = match.end()

        if position < len(line):
            tags = (base_tag,) if base_tag else ()
            output.insert("end", line[position:], tags)

    def insert_code_block(language, lines):
        code_text = "\n".join(lines)

        header = tk.Frame(output, bg="#282c34")

        label = tk.Label(
            header,
            text=language or "Code",
            bg="#282c34",
            fg="#aab4c3",
            font=("Sans", 9, "bold")
        )
        label.pack(side="left", padx=10, pady=5)

        def copy_code(text=code_text):
            root.clipboard_clear()
            root.clipboard_append(text)
            root.update()

        copy_button = ttk.Button(
            header,
            text="Copy",
            command=copy_code
        )
        copy_button.pack(side="right", padx=8, pady=3)

        output.window_create("end", window=header)
        output.insert("end", "\n")

        for code_line in lines:
            output.insert("end", code_line + "\n", "code")

        output.insert("end", "\n")

    in_code = False
    code_lines = []
    code_language = ""

    for line in content.splitlines():
        stripped = line.strip()

        if stripped.startswith("```"):
            if not in_code:
                in_code = True
                code_language = stripped[3:].strip()
                code_lines = []
            else:
                insert_code_block(code_language, code_lines)
                in_code = False
                code_lines = []
            continue

        if in_code:
            code_lines.append(line)
            continue

        heading = re.match(r"^\s*(#{1,6})\s+(.*)", line)

        if heading:
            tag = "heading" if len(heading.group(1)) <= 2 else "subheading"
            insert_inline(heading.group(2), tag)
            output.insert("end", "\n")
            continue

        if re.match(r"^\s*[-*_]{3,}\s*$", line):
            output.insert("end", "─" * 45 + "\n")
            continue

        bullet = re.match(r"^(\s*)[-+*]\s+(.*)", line)
        numbered = re.match(r"^(\s*)(\d+[.)])\s+(.*)", line)

        if bullet:
            output.insert("end", bullet.group(1) + "• ")
            insert_inline(bullet.group(2))
        elif numbered:
            output.insert(
                "end",
                numbered.group(1) + numbered.group(2) + " "
            )
            insert_inline(numbered.group(3))
        else:
            insert_inline(line)

        output.insert("end", "\n")

    if in_code:
        insert_code_block(code_language, code_lines)

    output.config(state="disabled")
    output.yview_moveto(0)

    root.mainloop()


if __name__ == "__main__":
    if "--latest" in sys.argv:
        open_viewer()
