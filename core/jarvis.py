import subprocess
import os
import socket
import time
import threading
import queue
import json
import gc
import re
import tempfile
import wave
import tkinter as tk
from tkinter import ttk
from collections import deque
from pathlib import Path

import numpy as np
import webrtcvad
import onnxruntime as ort
from rnnoise_processor import suppress_noise

from filesystem import FilesystemContext
from router import route_request
from protocols import initialize_protocol
from text_input import text_input_window
from tray import TrayIcon


RATE = 16000
CHUNK_BYTES = 2560
SPEECH_START_THRESHOLD = 0.065
SPEECH_END_THRESHOLD = 0.050
SPEECH_START_TIMEOUT = 5.0
MAX_COMMAND_DURATION = 30.0
END_SILENCE_DURATION = 1.2
MIN_SPEECH_DURATION = 0.24
SPEAKER_THRESHOLD = 0.735
AUTHENTICATION_ENABLED = False

# Internal capture outcomes
SPEAKER_REJECTED = object()
AUTHENTICATED_NO_TRANSCRIPTION = object()
MIN_SPEAKER_DURATION = 0.6
PRE_ROLL_CHUNKS = 10

IDLE_TIMEOUT = 60


ECAPA_PATH = "models/speaker/ecapa-speechbrain.onnx"
FBANK_PATH = "models/speaker/fbank-80x201-f32.bin"
PROFILE_PATH = "data/voice_profile/enrollment_rnnoise_9_no_sample0.npz"
VOSK_PATH = "models/vosk-model-small-en-in-0.4"
WHISPER_BIN = "third_party/whisper.cpp/build/bin/whisper-cli"
WHISPER_MODEL = "third_party/whisper.cpp/models/ggml-tiny.bin"

matrix = None


def normalize(vector):
    return vector / max(np.linalg.norm(vector), 1e-12)


def extract_features(audio):
    global matrix

    if matrix is None:
        matrix = np.fromfile(FBANK_PATH, dtype=np.float32)
        if matrix.size != 80 * 201:
            raise ValueError("Invalid speaker feature matrix.")
        matrix = matrix.reshape(80, 201)

    padded = np.pad(audio, (200, 200))

    frames = np.lib.stride_tricks.sliding_window_view(
        padded, 400
    )[::160]

    window = np.hamming(401)[:-1]

    spectrum = np.abs(
        np.fft.rfft(frames * window, n=400)
    ) ** 2

    fbanks = spectrum @ matrix.T
    fbanks = 10 * np.log10(np.maximum(fbanks, 1e-10))
    fbanks = np.maximum(fbanks, np.max(fbanks) - 80)
    fbanks -= np.mean(fbanks, axis=0, keepdims=True)

    return fbanks.astype(np.float32)


def read_chunk(stream, size):
    data = bytearray()

    while len(data) < size:
        part = stream.read(size - len(data))

        if not part:
            return None

        data.extend(part)

    return bytes(data)


def start_microphone():
    return subprocess.Popen(
        [
            "parec",
            "--raw",
            "--format=s16le",
            f"--rate={RATE}",
            "--channels=1",
            "--device=@DEFAULT_SOURCE@"
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        bufsize=0
    )


def stop_microphone(process):
    if process and process.poll() is None:
        process.terminate()
        process.wait()


def load_session_models():
    print("\n[JARVIS] Loading active-session models...")

    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL

    ecapa = ort.InferenceSession(
        ECAPA_PATH,
        sess_options=options,
        providers=["CPUExecutionProvider"]
    )

    profile = np.load(PROFILE_PATH)
    enrolled = profile["embeddings"]
    centroid = profile["centroid"]

    print("[JARVIS] Active-session models ready.")

    return ecapa, enrolled, centroid, profile



def authenticate_wake_audio(raw_audio):
    """Verify the speaker using the audio captured around the wake phrase."""
    if not AUTHENTICATION_ENABLED:
        return True
    ecapa = None
    profile = None

    try:
        if not raw_audio:
            return False

        vad = webrtcvad.Vad(3)
        frame_bytes = 640
        voiced_frames = 0

        for offset in range(
            0, len(raw_audio) - frame_bytes + 1, frame_bytes
        ):
            frame = raw_audio[offset:offset + frame_bytes]
            if vad.is_speech(frame, RATE):
                voiced_frames += 1

        speech_duration = voiced_frames * 0.020
        print(f"[JARVIS] Wake speech duration: {speech_duration:.2f}s")

        if speech_duration < MIN_SPEAKER_DURATION:
            print("[JARVIS] Insufficient wake speech. Rejected.")
            return False

        # Locate the voiced region and retain 200 ms of context.
        voiced_positions = []

        for offset in range(
            0, len(raw_audio) - frame_bytes + 1, frame_bytes
        ):
            frame = raw_audio[offset:offset + frame_bytes]
            if vad.is_speech(frame, RATE):
                voiced_positions.append(offset)

        start = max(0, voiced_positions[0] - 6400)
        end = min(
            len(raw_audio),
            voiced_positions[-1] + frame_bytes + 6400
        )

        speech_audio = raw_audio[start:end]

        ecapa, enrolled, _, profile = load_session_models()

        audio = (
            np.frombuffer(speech_audio, dtype=np.int16)
            .astype(np.float32) / 32768.0
        )

        audio = suppress_noise(audio)
        features = extract_features(audio)

        inputs = {
            "features": features[np.newaxis, :, :],
            "feature_lens": np.array(
                [features.shape[0]], dtype=np.float32
            )
        }

        embedding = ecapa.run(["embedding"], inputs)[0][0]
        embedding = normalize(embedding)

        scores = enrolled @ embedding
        top_indices = np.argsort(scores)[-3:][::-1]
        print(
            "[JARVIS] Top enrollment matches:",
            [(int(i), round(float(scores[i]), 4)) for i in top_indices]
        )
        best_match = float(np.max(scores))

        print(f"[JARVIS] Wake speaker score: {best_match:.4f}")

        if not np.isfinite(best_match):
            return False

        return best_match >= SPEAKER_THRESHOLD

    except Exception as error:
        print(f"[JARVIS] Wake authentication failed: {error}")
        return False

    finally:
        if ecapa is not None:
            del ecapa
        if profile is not None:
            del profile
        gc.collect()


def is_text_input_command(text):
    text = re.sub(r"[^\w\s]", "", text.lower())
    text = " ".join(text.split())

    if text.startswith("jarvis "):
        text = text[7:]

    return text in {
        "open text input",
        "open text box",
        "open command box",
        "text input",
        "type a command"
    }


def open_text_input():
    result = {"text": None}

    root = tk.Tk()
    root.title("JARVIS — Text Input")
    root.geometry("850x600")
    root.minsize(550, 350)
    root.configure(bg="#1e1e1e")

    root.attributes("-topmost", True)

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

    def submit():
        text = editor.get("1.0", "end-1c")
        result["text"] = text if text.strip() else None
        root.destroy()

    def cancel():
        root.destroy()

    cancel_button = tk.Button(
        button_frame,
        text="Cancel",
        command=cancel,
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

    root.protocol("WM_DELETE_WINDOW", cancel)
    root.bind("<Control-Return>", lambda event: submit())
    editor.focus_set()

    root.mainloop()
    return result["text"]


def is_sleep_command(text):
    text = re.sub(r"[^\w\s]", "", text.lower())
    text = " ".join(text.split())

    sleep_phrases = {
        "bye",
        "goodbye",
        "bye jarvis",
        "goodbye jarvis",
        "sleep",
        "sleep jarvis",
        "go to sleep",
        "go to sleep jarvis",
        "enter dormancy",
        "jarvis sleep"
    }

    return text in sleep_phrases


def speak_response(response):
    from tts import speak

    notification_id = None
    finish_notification = None

    try:
        from response_display import prepare_response, finish_response
        notification_id = prepare_response(response)
        finish_notification = finish_response
    except Exception as error:
        print(f"[JARVIS Display] Unavailable: {error}")

    try:
        success = speak(response)

        if not success:
            print("[JARVIS] Voice output unavailable.")

        return success

    except Exception as error:
        print(f"[JARVIS] Speech system error: {error}")
        return False

    finally:
        if notification_id and finish_notification:
            finish_notification(notification_id)



def monitor_network(stop_event):
    previous_connected = None
    greeted = False

    while not stop_event.is_set():
        try:
            result = subprocess.run(
                ["nmcli", "-t", "-f", "CONNECTIVITY", "general"],
                capture_output=True,
                text=True,
                timeout=5
            )

            if result.returncode != 0:
                stop_event.wait(10)
                continue

            state = result.stdout.strip().lower()
            if state not in {"full", "limited", "portal", "none"}:
                stop_event.wait(10)
                continue

            connected = state == "full"

            if previous_connected is None:
                if connected:
                    print("[JARVIS] Internet connection available.")
                    announce_startup_greeting()
                    greeted = True
                else:
                    speak_response(
                        "Internet connection unavailable, sir."
                    )

            elif connected and not previous_connected:
                speak_response("Connected to the internet, sir.")

                if not greeted:
                    announce_startup_greeting()
                    greeted = True

            elif not connected and previous_connected:
                speak_response("Internet connection lost, sir.")

            previous_connected = connected

        except Exception as error:
            print(f"[JARVIS] Network monitor warning: {error}")

        stop_event.wait(10)


def announce_startup_greeting():
    hour = time.localtime().tm_hour

    if 5 <= hour < 12:
        greeting = "Good morning"
    elif 12 <= hour < 17:
        greeting = "Good afternoon"
    else:
        greeting = "Good evening"

    speak_response(
        f"{greeting}, sir. JARVIS is online and ready."
    )
    speak_response("Connected to the internet, sir.")


def announce_cloud(message):
    print(f"\\n[JARVIS] {message}")
    speak_response(message)


def capture_command(
    vosk_model_holder, ecapa, enrolled, centroid,
    max_total_duration=None, stop_event=None
):
    print("\\n[JARVIS] Listening for your command...")

    vad = webrtcvad.Vad(3)
    frame_bytes = 640  # 20 ms at 16 kHz, mono, S16_LE

    microphone = start_microphone()
    recorded_chunks = []
    pre_roll = []
    start_history = []

    speech_started = False
    voiced_frames = 0
    silence_frames = 0

    silence_limit = int(
        END_SILENCE_DURATION * 1000 / 20
    )

    start_time = time.monotonic()
    speech_start_time = None

    try:
        while True:
            if stop_event is not None and stop_event.is_set():
                print("[JARVIS] Push-to-talk recording stopped.")
                break

            chunk = read_chunk(
                microphone.stdout, CHUNK_BYTES
            )

            if chunk is None:
                break

            if len(chunk) % frame_bytes != 0:
                print("[JARVIS] Invalid audio frame. Capture rejected.")
                break

            frame_results = []

            for offset in range(0, len(chunk), frame_bytes):
                frame = chunk[offset:offset + frame_bytes]
                frame_results.append(
                    vad.is_speech(frame, RATE)
                )

            chunk_voiced_frames = sum(frame_results)

            # Require at least two voiced frames to start speech.
            chunk_is_speech = chunk_voiced_frames >= 3

            now = time.monotonic()

            if (
                max_total_duration is not None
                and now - start_time >= max_total_duration
            ):
                print("[JARVIS] Interruption listening window expired.")
                break

            if (
                stop_event is not None
                and now - start_time >= MAX_COMMAND_DURATION
            ):
                print("[JARVIS] Maximum recording duration reached.")
                break

            if not speech_started:
                pre_roll.append((chunk, chunk_voiced_frames))

                if len(pre_roll) > PRE_ROLL_CHUNKS:
                    pre_roll.pop(0)

                start_history.append(chunk_is_speech)

                if len(start_history) > 3:
                    start_history.pop(0)

                if sum(start_history) >= 2:
                    speech_started = True
                    speech_start_time = now

                    recorded_chunks.extend(
                        audio_chunk
                        for audio_chunk, _ in pre_roll
                    )

                    voiced_frames = sum(
                        frame_count
                        for _, frame_count in pre_roll
                    )

                    print("[JARVIS] Speech detected.")

                elif (
                    stop_event is None
                    and now - start_time >= SPEECH_START_TIMEOUT
                ):
                    print("[JARVIS] No speech detected.")
                    break

                continue

            recorded_chunks.append(chunk)
            voiced_frames += chunk_voiced_frames

            # Count actual silent frames, even when a chunk
            # contains occasional background speech/noise.
            silence_frames += len(frame_results) - chunk_voiced_frames

            if chunk_voiced_frames >= 3:
                silence_frames = 0

            if stop_event is not None:
                if now - start_time >= MAX_COMMAND_DURATION:
                    print("[JARVIS] Maximum recording duration reached.")
                    break
            else:
                if now - speech_start_time >= MAX_COMMAND_DURATION:
                    print("[JARVIS] Maximum recording duration reached.")
                    break

                if silence_frames >= silence_limit:
                    break

    except Exception as error:
        print(f"[JARVIS] VAD capture failed: {error}")
        print("[JARVIS] Capture failed. Access rejected.")
        return SPEAKER_REJECTED

    finally:
        stop_microphone(microphone)

    if not speech_started:
        return None

    speech_duration = voiced_frames * 0.020

    if speech_duration < MIN_SPEAKER_DURATION:
        print("[JARVIS] Speech too short. Recording discarded.")
        return None

    raw_audio = b"".join(recorded_chunks)

    duration = len(raw_audio) / (RATE * 2)
    print(f"[JARVIS] Recorded {duration:.2f} seconds.")
    print(f"[JARVIS] Detected speech: {speech_duration:.2f} seconds.")

    best_match = None
    if AUTHENTICATION_ENABLED:
        # Mandatory speaker verification before speech recognition.
        try:
            # Match wake authentication: isolate speech with 200 ms context.
            vad = webrtcvad.Vad(3)
            frame_bytes = 640
            voiced_positions = []

            for offset in range(
                0, len(raw_audio) - frame_bytes + 1, frame_bytes
            ):
                frame = raw_audio[offset:offset + frame_bytes]
                if vad.is_speech(frame, RATE):
                    voiced_positions.append(offset)

            if not voiced_positions:
                print("[JARVIS] No voiced region found. Access rejected.")
                return SPEAKER_REJECTED

            speech_start = max(0, voiced_positions[0] - 6400)
            speech_end = min(
                len(raw_audio),
                voiced_positions[-1] + frame_bytes + 6400
            )

            speech_audio = raw_audio[speech_start:speech_end]
            print(
                f"[JARVIS] Verification segment: "
                f"{len(speech_audio) / (RATE * 2):.2f} seconds."
            )

            audio = (
                np.frombuffer(speech_audio, dtype=np.int16)
                .astype(np.float32) / 32768.0
            )

            audio = suppress_noise(audio)
            features = extract_features(audio)

            inputs = {
                "features": features[np.newaxis, :, :],
                "feature_lens": np.array(
                    [features.shape[0]], dtype=np.float32
                )
            }

            embedding = ecapa.run(
                ["embedding"], inputs
            )[0][0]

            embedding = normalize(embedding)

            scores = enrolled @ embedding
            top_indices = np.argsort(scores)[-3:][::-1]
            print(
                "[JARVIS] Top enrollment matches:",
                [(int(i), round(float(scores[i]), 4)) for i in top_indices]
            )
            best_match = float(np.max(scores))

            if not np.isfinite(best_match):
                print("[JARVIS] Invalid speaker score. Access rejected.")
                return SPEAKER_REJECTED

            print(f"[JARVIS] Best enrollment match: {best_match:.4f}")

            if best_match < SPEAKER_THRESHOLD:
                print("[JARVIS] Speaker not recognized. Access rejected.")
                return SPEAKER_REJECTED

            print("[JARVIS] Speaker verification passed.")

        except Exception as error:
            print(f"[JARVIS] Speaker verification failed: {error}")
            print("[JARVIS] Access rejected.")
            return SPEAKER_REJECTED

    transcription = ""

    try:
        with tempfile.NamedTemporaryFile(suffix=".wav") as audio_file:
            with wave.open(audio_file.name, "wb") as wav_file:
                wav_file.setnchannels(1)
                wav_file.setsampwidth(2)
                wav_file.setframerate(RATE)
                wav_file.writeframes(raw_audio)

            result = subprocess.run(
                [
                    WHISPER_BIN, "-m", WHISPER_MODEL,
                    "-f", audio_file.name, "-l", "en",
                    "-nt", "-t", "2"
                ],
                capture_output=True, text=True, timeout=30, check=True
            )
            transcription = result.stdout.strip()

        if not transcription:
            raise RuntimeError("Whisper returned an empty transcription")

        print("[JARVIS] Transcribed with Whisper Tiny.")

    except Exception as error:
        print(f"[JARVIS] Whisper unavailable ({error}); using Vosk fallback.")
        try:
            from vosk import Model as VoskModel, KaldiRecognizer

            if vosk_model_holder[0] is None:
                print("[JARVIS] Loading Vosk fallback model...")
                vosk_model_holder[0] = VoskModel(VOSK_PATH)

            recognizer = KaldiRecognizer(vosk_model_holder[0], RATE)
            recognizer.SetMaxAlternatives(5)
            recognizer.AcceptWaveform(raw_audio)

            recognition = json.loads(recognizer.FinalResult())
            alternatives = recognition.get("alternatives", [])

            transcription = (
                alternatives[0]["text"] if alternatives
                else recognition.get("text", "")
            )

        except Exception as fallback_error:
            print(
                f"[JARVIS] Vosk fallback failed: {fallback_error}"
            )
            transcription = ""

    print("\\n========== JARVIS RESULTS ==========")
    if AUTHENTICATION_ENABLED:
        print(f"Best enrollment match: {best_match:.4f}")

    if (
        not transcription
        or not transcription.strip()
        or (
            transcription.strip().startswith("[")
            and transcription.strip().endswith("]")
        )
        or (
            transcription.strip().startswith("(")
            and transcription.strip().endswith(")")
        )
    ):
        print("[Nothing recognized]")
        return AUTHENTICATED_NO_TRANSCRIPTION

    print(f"\\nRecognized command: {transcription}")
    if AUTHENTICATION_ENABLED:
        print("Speaker verification passed.")

    return transcription



def interrupt_listener(
    server, stop_event, vosk_model_holder, ecapa, enrolled, centroid
):
    from tts import is_speaking, pause_speech, resume_speech, stop_speech

    while not stop_event.is_set():
        try:
            connection, _ = server.accept()
        except socket.timeout:
            continue
        except OSError:
            break

        with connection:
            try:
                request = connection.recv(32)
            except OSError:
                continue

        if request != b"interrupt" or not is_speaking():
            continue

        if not pause_speech():
            continue

        print("[JARVIS] Speech paused. Listening for interruption...")

        try:
            transcription = capture_command(
                vosk_model_holder,
                ecapa,
                enrolled,
                centroid,
                max_total_duration=5.0
            )

            if isinstance(transcription, str):
                command = re.sub(
                    r"[^\w\s]", "", transcription.lower()
                ).strip()
            else:
                command = ""

            if command in {"disregard", "this regard", "dis regard", "stop"}:
                print("[JARVIS] Current response cancelled.")
                stop_speech()
                speak_response("Understood. I've cancelled that response.")
            elif command == "continue":
                print("[JARVIS] Resuming speech.")
                resume_speech()
            else:
                print("[JARVIS] No interruption command. Resuming speech.")
                resume_speech()

        except Exception as error:
            print(f"[JARVIS] Interruption error: {error}")
            resume_speech()


class ActivationController:
    def __init__(self):
        self.lock = threading.Lock()
        self.tray = None
        self.wake_event = threading.Event()
        self.recording_start_event = threading.Event()
        self.active = False
        self.accepting_ptt = False
        self.recording_state = "idle"
        self.recording_stop_event = None
        self.typed_queue = queue.Queue()

    def submit_text(self, text):
        self.typed_queue.put(text)

        with self.lock:
            if not self.active:
                self.wake_event.set()
            elif self.recording_state == "recording":
                if self.recording_stop_event:
                    self.recording_stop_event.set()

    def toggle(self):
        with self.lock:
            if not self.active:
                self.wake_event.set()
                return

            if not self.accepting_ptt:
                return

            if self.recording_state == "recording":
                self.recording_stop_event.set()
            elif self.recording_state == "idle":
                self.recording_state = "requested"
                self.recording_start_event.set()
            elif self.recording_state == "requested":
                self.recording_state = "stop_requested"

    def set_active(self, value):
        with self.lock:
            self.active = value
            self.accepting_ptt = False
            self.recording_state = "idle"
            self.recording_stop_event = None
            self.recording_start_event.clear()

        if self.tray:
            self.tray.set_state(
                "active" if value else "dormant"
            )

    def begin_initial_recording(self):
        with self.lock:
            self.recording_state = "recording"
            self.recording_stop_event = threading.Event()
            self.accepting_ptt = True
            stop_event = self.recording_stop_event

        if self.tray:
            self.tray.set_state("listening")

        return stop_event

    def allow_ptt(self):
        with self.lock:
            self.accepting_ptt = True

    def wait_and_begin_recording(self, timeout):
        deadline = time.monotonic() + timeout

        while True:
            if not self.typed_queue.empty():
                return None

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None

            if self.recording_start_event.wait(min(0.1, remaining)):
                break

        with self.lock:
            self.recording_start_event.clear()

            if not self.typed_queue.empty():
                self.recording_state = "idle"
                return None

            if self.recording_state not in {"requested", "stop_requested"}:
                return None

            self.recording_stop_event = threading.Event()
            if self.recording_state == "stop_requested":
                self.recording_stop_event.set()

            self.recording_state = "recording"
            stop_event = self.recording_stop_event

        if self.tray:
            self.tray.set_state("listening")

        return stop_event

    def finish_recording(self):
        with self.lock:
            self.recording_state = "idle"
            self.recording_stop_event = None
            self.accepting_ptt = False

        if self.tray:
            self.tray.set_state("active")


def active_session(controller):
    ecapa = None
    vosk_model = [None]
    profile = None

    try:
        enrolled = None
        centroid = None

        if AUTHENTICATION_ENABLED:
            ecapa, enrolled, centroid, profile = load_session_models()

        last_interaction = time.monotonic()
        start_immediately = True

        conversation_history = []
        filesystem_context = FilesystemContext()

        interrupt_stop = threading.Event()
        interrupt_server = None
        interrupt_thread = None
        interrupt_socket_path = None

        runtime_dir = os.environ.get("XDG_RUNTIME_DIR")
        if runtime_dir:
            interrupt_socket_path = (
                Path(runtime_dir) / "jarvis-interrupt.sock"
            )

            try:
                interrupt_socket_path.unlink(missing_ok=True)

                interrupt_server = socket.socket(
                    socket.AF_UNIX, socket.SOCK_STREAM
                )
                interrupt_server.bind(str(interrupt_socket_path))
                interrupt_socket_path.chmod(0o600)
                interrupt_server.listen(2)
                interrupt_server.settimeout(0.2)

                interrupt_thread = threading.Thread(
                    target=interrupt_listener,
                    args=(
                        interrupt_server,
                        interrupt_stop,
                        vosk_model,
                        ecapa,
                        enrolled,
                        centroid
                    ),
                    daemon=True,
                    name="JARVIS-Interrupt-Listener"
                )
                interrupt_thread.start()
                print("[JARVIS] Speech interruption shortcut ready.")

            except OSError as error:
                print(
                    f"[JARVIS] Interruption listener unavailable: {error}"
                )
                if interrupt_server:
                    interrupt_server.close()
                    interrupt_server = None

        consecutive_rejections = 0

        print("\\n====================================")
        print("       JARVIS ACTIVE SESSION")
        print("====================================")
        print("Press Ctrl + Space to start/stop recording.")
        print("Automatic dormancy after 60 seconds idle.\\n")

        while True:
            try:
                transcription = controller.typed_queue.get_nowait()
                typed_input = True
            except queue.Empty:
                typed_input = False

            if typed_input:
                start_immediately = False
                print("[JARVIS] Processing typed input.")

            else:
                if start_immediately:
                    stop_event = controller.begin_initial_recording()
                    start_immediately = False
                else:
                    remaining = IDLE_TIMEOUT - (
                        time.monotonic() - last_interaction
                    )

                    if remaining <= 0:
                        break

                    controller.allow_ptt()
                    stop_event = controller.wait_and_begin_recording(
                        remaining
                    )

                    if stop_event is None:
                        continue

                print("[JARVIS] Recording... Press Ctrl + Space to submit.")

                try:
                    transcription = capture_command(
                        vosk_model,
                        ecapa,
                        enrolled,
                        centroid,
                        stop_event=stop_event
                    )
                finally:
                    controller.finish_recording()

                print("[JARVIS] Recording finished.")

            last_interaction = time.monotonic()

            if transcription is SPEAKER_REJECTED:
                consecutive_rejections += 1
                print(
                    f"[JARVIS] Authentication rejection "
                    f"{consecutive_rejections}/3."
                )

                if consecutive_rejections >= 3:
                    print(
                        "[JARVIS] Three consecutive authentication "
                        "failures. Entering dormancy."
                    )
                    return

                continue

            if transcription is AUTHENTICATED_NO_TRANSCRIPTION:
                consecutive_rejections = 0
                continue

            if transcription is None:
                continue

            if is_text_input_command(transcription):
                print("[JARVIS] Opening text input...")
                text_input_window.show()
                continue

            consecutive_rejections = 0
            last_interaction = time.monotonic()

            if is_sleep_command(transcription):
                response = (
                    "Understood. Entering dormancy. "
                    "Press Ctrl + Space when you need me."
                )

                print("\\nJARVIS:", response)
                speak_response(response)

                print("\\n[JARVIS] Manual dormancy requested.")
                return

            result = route_request(
                transcription,
                announce=announce_cloud,
                history=conversation_history,
                filesystem_context=filesystem_context
            )

            response = result["response"]

            if result.get("provider"):
                print(f"[JARVIS] Cloud provider: {result['provider']}")

            print("\\nJARVIS:", response)
            speak_response(response)

            from commands import recognize_intent
            if recognize_intent(transcription) == "jarvis_restart":
                print("[JARVIS] Self-restart requested.")
                return True

            # Idle time begins after JARVIS finishes speaking.
            last_interaction = time.monotonic()

        print("\\n[JARVIS] 60 seconds of inactivity detected.")

        response = (
            "We've been idle for a minute. "
            "Entering dormancy, sir."
        )
        print("\\nJARVIS:", response)
        speak_response(response)

        print("[JARVIS] Entering dormancy.")

    finally:
        controller.set_active(False)

        print("\\n[JARVIS] Releasing active-session models...")

        interrupt_stop.set()

        if interrupt_server:
            interrupt_server.close()

        if interrupt_thread:
            interrupt_thread.join(timeout=6.5)

        if interrupt_socket_path:
            interrupt_socket_path.unlink(missing_ok=True)

        try:
            from tts import unload_voice
            unload_voice()
        except Exception as error:
            print(f"[JARVIS] TTS cleanup warning: {error}")

        del ecapa
        del vosk_model
        del profile

        gc.collect()

        print("[JARVIS] Active-session resources released.")

def activation_listener(server, controller, stop_event):
    while not stop_event.is_set():
        try:
            connection, _ = server.accept()
        except socket.timeout:
            continue
        except OSError:
            break

        with connection:
            try:
                request = connection.recv(32)
            except OSError:
                continue

        if request == b"activate":
            controller.toggle()


def main():
    # Initialize and announce GameDev before accepting activation requests.
    active_protocol = initialize_protocol()
    speak_response(f"{active_protocol} Protocol is active, sir.")
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR")

    if not runtime_dir:
        raise RuntimeError("XDG_RUNTIME_DIR is unavailable.")

    socket_path = Path(runtime_dir) / "jarvis-activate.sock"

    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)

    if socket_path.exists():
        probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            probe.settimeout(0.2)
            probe.connect(str(socket_path))
            raise RuntimeError("JARVIS is already running.")
        except ConnectionRefusedError:
            socket_path.unlink(missing_ok=True)
        except FileNotFoundError:
            pass
        finally:
            probe.close()

    server.bind(str(socket_path))
    socket_path.chmod(0o600)
    server.listen(4)
    server.settimeout(0.2)

    controller = ActivationController()

    text_input_window.start(controller.submit_text)

    tray = TrayIcon(text_input_window.show)
    tray.start()
    controller.tray = tray

    from tts import is_speaking, set_state_callback

    def update_tray_state():
        if is_speaking():
            tray.set_state("speaking")
            return

        with controller.lock:
            if controller.recording_state == "recording":
                state = "listening"
            elif controller.active:
                state = "active"
            else:
                state = "dormant"

        tray.set_state(state)

    set_state_callback(update_tray_state)
    update_tray_state()

    listener_stop = threading.Event()

    listener_thread = threading.Thread(
        target=activation_listener,
        args=(server, controller, listener_stop),
        daemon=True,
        name="JARVIS-Activation-Listener"
    )
    listener_thread.start()

    print("\\n====================================")
    print("          JARVIS v0.4")
    print("====================================")
    print("JARVIS is running in the background.")
    print("Press Ctrl + Space to activate/record.")
    print("Microphone remains inactive while dormant.\\n")

    network_stop = threading.Event()
    network_thread = threading.Thread(
        target=monitor_network,
        args=(network_stop,),
        daemon=True,
        name="JARVIS-Network-Monitor"
    )
    network_thread.start()

    restart_requested = False

    try:
        while True:
            controller.wake_event.wait()
            controller.wake_event.clear()

            controller.set_active(True)

            print("\\n[JARVIS] Activation requested.")
            speak_response("Yes, sir?")

            try:
                if active_session(controller):
                    restart_requested = True
                    break
            except Exception as error:
                print(f"\\n[JARVIS] Session error: {error}")
                controller.set_active(False)

            gc.collect()
            print("\\n[JARVIS] Dormant. Press Ctrl + Space to activate.")

    except KeyboardInterrupt:
        print("\\nStopping JARVIS...")

    finally:
        controller.set_active(False)
        tray.stop()
        listener_stop.set()
        network_stop.set()

        server.close()
        listener_thread.join(timeout=2)
        network_thread.join(timeout=2)

        socket_path.unlink(missing_ok=True)

        print("[JARVIS] Activation listener closed.")
        print("[JARVIS] Shut down.")

    if restart_requested:
        raise SystemExit(42)


if __name__ == "__main__":
    main()
