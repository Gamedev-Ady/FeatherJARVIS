import ctypes
import numpy as np
from scipy.signal import resample_poly

LIBRARY = "/lib64/librnnoise.so.0"
INPUT_RATE = 16000
RNNOISE_RATE = 48000
FRAME_SIZE = 480

lib = ctypes.CDLL(LIBRARY)

lib.rnnoise_create.argtypes = [ctypes.c_void_p]
lib.rnnoise_create.restype = ctypes.c_void_p

lib.rnnoise_destroy.argtypes = [ctypes.c_void_p]

lib.rnnoise_process_frame.argtypes = [
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_float),
    ctypes.POINTER(ctypes.c_float),
]
lib.rnnoise_process_frame.restype = ctypes.c_float


def suppress_noise(audio):
    """Process mono float32 audio at 16 kHz using RNNoise."""

    audio = np.asarray(audio, dtype=np.float32)

    if audio.ndim != 1:
        raise ValueError("Expected mono audio.")

    if not np.all(np.isfinite(audio)):
        raise ValueError("Audio contains invalid values.")

    # Convert 16 kHz audio to RNNoise's required 48 kHz.
    audio_48k = (resample_poly(audio, 3, 1) * 32768.0).astype(np.float32)

    # RNNoise requires complete 480-sample frames.
    padding = (-len(audio_48k)) % FRAME_SIZE
    if padding:
        audio_48k = np.pad(audio_48k, (0, padding))

    state = lib.rnnoise_create(None)
    if not state:
        raise RuntimeError("RNNoise initialization failed.")

    output = np.empty_like(audio_48k)

    try:
        for start in range(0, len(audio_48k), FRAME_SIZE):
            end = start + FRAME_SIZE

            frame_in = np.ascontiguousarray(
                audio_48k[start:end], dtype=np.float32
            )
            frame_out = np.empty(FRAME_SIZE, dtype=np.float32)

            lib.rnnoise_process_frame(
                state,
                frame_out.ctypes.data_as(
                    ctypes.POINTER(ctypes.c_float)
                ),
                frame_in.ctypes.data_as(
                    ctypes.POINTER(ctypes.c_float)
                ),
            )

            output[start:end] = frame_out
    finally:
        lib.rnnoise_destroy(state)

    # Return to 16 kHz and remove padding.
    output_16k = resample_poly(output / 32768.0, 1, 3)
    return output_16k[:len(audio)].astype(np.float32)
