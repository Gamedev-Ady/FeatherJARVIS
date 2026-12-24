import queue
import threading
import tkinter as tk
from tkinter import ttk


class TextInputWindow:
    def __init__(self):
        self.events = queue.Queue()
        self.thread = None
        self.on_submit = None
        self.ready = threading.Event()

    def start(self, on_submit):
        if self.thread and self.thread.is_alive():
            return

        self.on_submit = on_submit
        self.thread = threading.Thread(
            target=self._run,
            daemon=True,
            name="JARVIS-Text-Input"
        )
        self.thread.start()

    def show(self):
        self.events.put("show")

    def hide(self):
        self.events.put("hide")

    def stop(self):
        self.events.put("stop")

    def _run(self):
        root = tk.Tk()
        root.title("JARVIS — Text Input")
        root.geometry("850x600")
        root.minsize(550, 350)
        root.configure(bg="#1e1e1e")

        container = tk.Frame(root, bg="#1e1e1e", padx=16, pady=16)
        container.pack(fill="both", expand=True)

        heading = tk.Label(
            container,
            text="Enter your command or message",
            bg="#1e1e1e",
            fg="#ffffff",
            font=("Sans", 14, "bold"),
            anchor="w"
        )
        heading.pack(fill="x", pady=(0, 12))

        editor_frame = tk.Frame(container, bg="#1e1e1e")
        editor_frame.pack(fill="both", expand=True)

        editor = tk.Text(
            editor_frame,
            wrap="word",
            undo=True,
            bg="#292929",
            fg="#eeeeee",
            insertbackground="#ffffff",
            selectbackground="#355f85",
            font=("Monospace", 11),
            padx=12,
            pady=12,
            relief="flat",
            borderwidth=0
        )
        editor.pack(side="left", fill="both", expand=True)

        scrollbar = ttk.Scrollbar(
            editor_frame,
            orient="vertical",
            command=editor.yview
        )
        scrollbar.pack(side="right", fill="y")
        editor.configure(yscrollcommand=scrollbar.set)

        button_frame = tk.Frame(container, bg="#1e1e1e")
        button_frame.pack(fill="x", pady=(14, 0))

        def hide_window():
            editor.delete("1.0", "end")
            root.withdraw()

        def submit():
            text = editor.get("1.0", "end-1c").strip()

            if not text:
                return

            editor.delete("1.0", "end")
            self.on_submit(text)
            editor.focus_set()

        cancel_button = tk.Button(
            button_frame,
            text="Cancel",
            command=hide_window,
            bg="#383838",
            fg="#ffffff",
            activebackground="#484848",
            activeforeground="#ffffff",
            relief="flat",
            padx=20,
            pady=8
        )
        cancel_button.pack(side="right", padx=(8, 0))

        submit_button = tk.Button(
            button_frame,
            text="Submit",
            command=submit,
            bg="#315f85",
            fg="#ffffff",
            activebackground="#3d719c",
            activeforeground="#ffffff",
            relief="flat",
            padx=20,
            pady=8
        )
        submit_button.pack(side="right")

        root.bind("<Control-Return>", lambda event: submit())
        root.protocol("WM_DELETE_WINDOW", hide_window)

        def process_events():
            try:
                while True:
                    event = self.events.get_nowait()

                    if event == "show":
                        root.deiconify()
                        root.lift()
                        editor.focus_set()

                    elif event == "hide":
                        root.withdraw()

                    elif event == "stop":
                        root.destroy()
                        return

            except queue.Empty:
                pass

            root.after(50, process_events)

        root.withdraw()
        self.ready.set()
        root.after(50, process_events)
        root.mainloop()


text_input_window = TextInputWindow()
