"""
backend/agents/local_tts.py — Local TTS using Kokoro-ONNX.

Model files live in models/ at the project root.
  models/kokoro-v1.0.onnx   (318 MB)
  models/voices.bin          (28 MB)

Fallback chain for TTS:
  1. AIC100 MeloTTS-EN (if QAIC_API_KEY + VPN, via /api/tts/speak)
  2. Kokoro-ONNX local  (models/kokoro-v1.0.onnx + models/voices.bin)
  3. pyttsx3 Windows SAPI (guaranteed, always available)
"""
import io, os, time, threading, wave
from pathlib import Path
import numpy as np

_kokoro_lock = threading.Lock()
_kokoro      = None

_MODELS_DIR  = Path(__file__).parent.parent.parent / "models"
_ONNX_PATH   = os.getenv("KOKORO_ONNX_PATH",  str(_MODELS_DIR / "kokoro-v1.0.onnx"))
_VOICES_PATH = os.getenv("KOKORO_VOICES_PATH", str(_MODELS_DIR / "voices.bin"))


def _load_kokoro():
    global _kokoro
    if _kokoro is not None:
        return _kokoro
    from kokoro_onnx import Kokoro
    print(f"[LocalTTS] Loading Kokoro from {_ONNX_PATH}")
    _kokoro = Kokoro(_ONNX_PATH, _VOICES_PATH)
    print("[LocalTTS] Kokoro ready")
    return _kokoro


def synthesize(text: str, voice: str = "af_heart") -> tuple[bytes, float]:
    """Returns (wav_bytes, latency_ms). wav_bytes is a valid WAV file."""
    text = text.strip()[:500]
    if not text:
        return b"", 0.0

    t0 = time.perf_counter()
    try:
        with _kokoro_lock:
            kokoro = _load_kokoro()
            samples, sample_rate = kokoro.create(text, voice=voice, speed=1.0)
        return _to_wav(samples, sample_rate), round((time.perf_counter() - t0) * 1000)
    except Exception as e:
        print(f"[LocalTTS] Kokoro error: {e}, falling back to pyttsx3")
        return _pyttsx3_fallback(text), round((time.perf_counter() - t0) * 1000)


def _to_wav(samples: np.ndarray, rate: int) -> bytes:
    buf = io.BytesIO()
    pcm = (samples * 32767).clip(-32768, 32767).astype(np.int16)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def _pyttsx3_fallback(text: str) -> bytes:
    import tempfile
    try:
        import pyttsx3
        engine = pyttsx3.init()
        engine.setProperty("rate", 160)
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            tmp = f.name
        engine.save_to_file(text, tmp)
        engine.runAndWait()
        engine.stop()
        with open(tmp, "rb") as f:
            data = f.read()
        os.unlink(tmp)
        return data
    except Exception as e:
        print(f"[LocalTTS] pyttsx3 failed: {e}")
        return b""


def warm_up():
    def _w():
        with _kokoro_lock:
            try:
                _load_kokoro()
            except Exception as e:
                print(f"[LocalTTS] Warm-up failed: {e}")
    threading.Thread(target=_w, daemon=True).start()
