import base64
import queue
import subprocess
import threading
import tkinter as tk
from tkinter import messagebox
from groq import Groq
from configuration import load_configuration, get_setting


VISION_MODEL = get_setting(
    "GROQ_VISION_MODEL", "qwen/qwen3.8-27b"
)

MAX_IMAGE_BYTES = 20 * 1024 * 1024


def analyze_image(image_bytes, question):
    load_configuration()

    api_key = get_setting("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("Groq API key is not configured.")

    encoded_bytes = base64.b64encode(image_bytes)
    encoded = encoded_bytes.decode("ascii")
    del encoded_bytes

    image_url = f"data:image/png;base64,{encoded}"
    del encoded

    client = Groq(
        api_key=api_key,
        timeout=30,
        max_retries=0
    )

    try:
        completion = client.chat.completions.create(
            model=VISION_MODEL,
            messages=[{
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": question or (
                            "Describe what is visible in this screenshot "
                            "and help me understand it."
                        )
                    },
                    {
                        "type": "image_url",
                        "image_url": {"url": image_url}
                    }
                ]
            }],
            temperature=0.2,
            max_completion_tokens=1500
        )

        return completion.choices[0].message.content

    finally:
        image_url = None
        client.close()


def run_vision_workflow():
    try:
        spectacle = subprocess.Popen(
            ["spectacle", "--new-instance", "--gui"],
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
    except OSError:
        return "I couldn't launch Spectacle."

    try:
        root = tk.Tk()
    except tk.TclError:
        return "I couldn't open the Vision window."

    root.title("JARVIS Vision")
    root.geometry("720x620")
    root.minsize(520, 420)

    # JARVIS dark theme
    root.configure(bg="#202124")
    root.option_add("*Background", "#202124")
    root.option_add("*Foreground", "#e8eaed")
    root.option_add("*Button.background", "#34373b")
    root.option_add("*Button.foreground", "#e8eaed")
    root.option_add("*Button.activeBackground", "#45494f")
    root.option_add("*Button.activeForeground", "#ffffff")
    root.option_add("*Button.disabledForeground", "#858585")
    root.option_add("*Entry.background", "#303134")
    root.option_add("*Entry.foreground", "#e8eaed")
    root.option_add("*Entry.insertBackground", "#ffffff")
    root.option_add("*Entry.selectBackground", "#526b91")

    image_bytes = None
    preview_image = None
    image_pasted = False
    uploading = False
    result = {"response": "Vision cancelled. No image was uploaded."}
    upload_queue = queue.Queue()

    tk.Label(
        root,
        text="JARVIS VISION",
        font=("Sans", 16, "bold")
    ).pack(pady=(14, 4))

    tk.Label(
        root,
        text="Capture and edit in Spectacle, then return here and press Ctrl+V."
    ).pack(pady=4)

    status = tk.Label(root, text="Waiting for your screenshot...")
    status.pack(pady=8)

    preview = tk.Label(root, text="No image pasted yet.")
    preview.pack(expand=True, padx=12, pady=8)

    question_label = tk.Label(root, text="What would you like me to examine?")
    question_label.pack(pady=(8, 2))

    question_entry = tk.Entry(root, width=75)
    question_entry.pack(padx=12, pady=4)

    buttons = tk.Frame(root)
    buttons.pack(pady=12)

    def paste_image(event=None):
        nonlocal image_bytes, preview_image, image_pasted

        if uploading:
            return "break"

        try:
            copied = subprocess.run(
                [
                    "wl-paste",
                    "--no-newline",
                    "--type", "image/png"
                ],
                capture_output=True,
                timeout=5
            )

            if copied.returncode != 0 or not copied.stdout:
                status.config(text="No PNG image found. Copy an image in Spectacle first.")
                return "break"

            if len(copied.stdout) > MAX_IMAGE_BYTES:
                status.config(text="Image exceeds Groq's 20 MB image limit.")
                return "break"

            new_preview = tk.PhotoImage(
                data=base64.b64encode(copied.stdout).decode("ascii")
            )

            image_bytes = bytearray(copied.stdout)
            del copied
            image_pasted = True

            factor = max(
                1,
                (new_preview.width() + 899) // 900,
                (new_preview.height() + 499) // 500
            )

            preview_image = new_preview.subsample(factor, factor)
            preview.config(image=preview_image, text="")
            status.config(
                text=f"Image received: {new_preview.width()} x {new_preview.height()}. Not uploaded."
            )
            send_button.config(state="normal")

        except Exception as error:
            status.config(text=f"Could not read or display image: {error}")

        return "break"

    def cancel():
        nonlocal image_bytes, preview_image

        if uploading:
            status.config(text="Upload is already in progress.")
            return

        result["response"] = "Vision cancelled. No image was uploaded."
        if image_bytes is not None:
            image_bytes[:] = b"\x00" * len(image_bytes)
            image_bytes = None
        preview.config(image="", text="Image cleared.")
        preview_image = None
        root.destroy()

    def check_upload():
        nonlocal uploading, image_bytes, preview_image

        try:
            success, value = upload_queue.get_nowait()
        except queue.Empty:
            if root.winfo_exists():
                root.after(100, check_upload)
            return

        uploading = False

        if success:
            result["response"] = value
            if image_bytes is not None:
                image_bytes[:] = b"\x00" * len(image_bytes)
                image_bytes = None
            preview.config(image="", text="Image cleared.")
            preview_image = None
            root.destroy()
        else:
            status.config(text=f"Vision request failed: {value}")
            send_button.config(state="normal")
            cancel_button.config(state="normal")

    def send_image():
        nonlocal uploading

        if image_bytes is None or uploading:
            return

        approved = messagebox.askyesno(
            "Confirm image upload",
            "This screenshot will be sent to Groq for analysis.\n\n"
            "Do you approve sending this image?",
            parent=root
        )

        if not approved:
            return

        uploading = True
        send_button.config(state="disabled")
        cancel_button.config(state="disabled")
        status.config(text="Sending approved image to Groq...")

        question = question_entry.get().strip()
        approved_image = image_bytes

        def worker():
            try:
                answer = analyze_image(
                    approved_image,
                    question
                )
                approved_image[:] = b"\x00" * len(approved_image)
                upload_queue.put((True, answer))
            except Exception as error:
                upload_queue.put((False, str(error)))

        threading.Thread(target=worker, daemon=True).start()
        root.after(100, check_upload)

    root.bind("<Control-v>", paste_image)
    root.bind("<Control-V>", paste_image)
    root.protocol("WM_DELETE_WINDOW", cancel)

    tk.Button(
        buttons,
        text="Paste screenshot (Ctrl+V)",
        command=paste_image
    ).pack(side="left", padx=5)

    send_button = tk.Button(
        buttons,
        text="Send to Groq",
        state="disabled",
        command=send_image
    )
    send_button.pack(side="left", padx=5)

    cancel_button = tk.Button(
        buttons,
        text="Cancel",
        command=cancel
    )
    cancel_button.pack(side="left", padx=5)

    root.iconify()
    root.mainloop()

    if image_bytes is not None:
        image_bytes[:] = b"\x00" * len(image_bytes)
    image_bytes = None
    preview_image = None

    return result["response"]
