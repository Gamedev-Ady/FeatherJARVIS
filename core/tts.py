import subprocess
import signal
import tempfile
import wave
import gc
import re
import threading
from functools import wraps
from pathlib import Path

from piper_tts import PiperVoice


PROJECT_DIR = Path(__file__).resolve().parent.parent
MODEL_PATH = PROJECT_DIR / "models/piper/en_GB-alan-medium.onnx"

voice = None

_tts_lock = threading.RLock()
_playback_lock = threading.Lock()
_playback_process = None
_playback_paused = False
_state_callback = None


def set_state_callback(callback):
    global _state_callback
    _state_callback = callback


def _notify_state_change():
    if _state_callback is not None:
        try:
            _state_callback()
        except Exception as error:
            print(f"[JARVIS TTS] State callback error: {error}")


def clean_for_speech(text: str) -> str:
    """Remove Markdown formatting before sending text to Piper."""
    text = re.sub(r"```[\w+-]*\n?", "", text)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"^\s{0,3}#{1,6}\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"\1", text)
    text = re.sub(r"(?<!\w)_([^_]+)_(?!\w)", r"\1", text)
    text = re.sub(r"^\s*[-+*]\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*\d+[.)]\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*[-*_]{3,}\s*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", text)
    return text.strip()

def synchronized(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        with _tts_lock:
            return func(*args, **kwargs)
    return wrapper


@synchronized
def load_voice():
    global voice

    if voice is None:
        print("[JARVIS TTS] Loading voice model...")

        if not MODEL_PATH.exists():
            raise FileNotFoundError(
                f"Voice model not found: {MODEL_PATH}"
            )

        voice = PiperVoice.load(str(MODEL_PATH))
        print("[JARVIS TTS] Voice loaded successfully.")


@synchronized
def unload_voice():
    global voice

    if voice is not None:
        del voice
        voice = None
        gc.collect()

        print("[JARVIS TTS] Voice unloaded.")


@synchronized
def speak(text: str):
    global _playback_process, _playback_paused

    if not text or not text.strip():
        return

    temp_path = None
    process = None

    try:
        load_voice()

        with tempfile.NamedTemporaryFile(
            suffix=".wav",
            prefix="jarvis_",
            delete=False
        ) as temp_file:
            temp_path = Path(temp_file.name)

        with wave.open(str(temp_path), "wb") as wav_file:
            voice.synthesize_wav(clean_for_speech(text), wav_file)

        process = subprocess.Popen(["pw-play", str(temp_path)])

        with _playback_lock:
            _playback_process = process
            _playback_paused = False

        _notify_state_change()
        process.wait()
        return process.returncode == 0

    except Exception as error:
        print(f"[JARVIS TTS] Error: {error}")
        return False

    finally:
        if process is not None:
            if process.poll() is None:
                process.terminate()
                process.wait()

            with _playback_lock:
                if _playback_process is process:
                    _playback_process = None
                    _playback_paused = False

            _notify_state_change()

        if temp_path and temp_path.exists():
            temp_path.unlink()


def is_speaking():
    with _playback_lock:
        return (
            _playback_process is not None
            and _playback_process.poll() is None
            and not _playback_paused
        )


def pause_speech():
    global _playback_paused

    with _playback_lock:
        if (
            _playback_process
            and _playback_process.poll() is None
            and not _playback_paused
        ):
            _playback_process.send_signal(signal.SIGSTOP)
            _playback_paused = True
        else:
            return False

    _notify_state_change()
    return True
    return False


def resume_speech():
    global _playback_paused

    with _playback_lock:
        if (
            _playback_process
            and _playback_process.poll() is None
            and _playback_paused
        ):
            _playback_process.send_signal(signal.SIGCONT)
            _playback_paused = False
        else:
            return False

    _notify_state_change()
    return True
    return False


def stop_speech():
    global _playback_paused

    with _playback_lock:
        if _playback_process and _playback_process.poll() is None:
            _playback_process.terminate()

            if _playback_paused:
                _playback_process.send_signal(signal.SIGCONT)
                _playback_paused = False

            return True

    return False


if __name__ == "__main__":
    print("\nJARVIS TTS TEST")

    speak(
        "Good evening. I am JARVIS. "
        "All systems are operational. "
        "How may I assist you?"
    )

    unload_voice()
