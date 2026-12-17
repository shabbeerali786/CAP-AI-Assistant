"""Offline English speech recognition module using Vosk and sounddevice."""

from array import array
from collections import deque
from dataclasses import dataclass
import json
from pathlib import Path
import queue
import threading
import time

from PySide6.QtCore import QThread, Signal

from modules.app_paths import get_resource_path
from modules.command_vocab import build_command_grammar_json

try:
    import sounddevice as sd
except ImportError:
    sd = None  # type: ignore[assignment]

try:
    import vosk
except ImportError:
    vosk = None  # type: ignore[assignment]

SAMPLE_RATE = 16000
BLOCK_SIZE = 2000  # 125 ms chunks at 16 kHz for responsive partials and endpointing
MAX_LISTEN_SECONDS = 15.0
SILENCE_AFTER_SPEECH_SECONDS = 1.5
MAX_ALTERNATIVES = 5
MIN_SPEECH_CONFIDENCE = 0.45

# Gain conditioning parameters (applied strictly in-memory for faint microphone levels)
QUIET_MIC_MIN_PEAK = 180
QUIET_MIC_MAX_PEAK = 2500
QUIET_MIC_TARGET_PEAK = 4500
QUIET_MIC_MAX_GAIN = 3.5

DEFAULT_VOSK_MODEL_DIR = get_resource_path("assets/models/vosk-model-small-en-us-0.15")

_MODEL_CACHE_LOCK = threading.Lock()
_CACHED_MODELS: dict[Path, object] = {}


@dataclass(frozen=True)
class InputStreamConfig:
    """Resolved Windows audio capture device configuration."""

    device: int | None
    hostapi_name: str
    device_name: str
    samplerate: int
    channels: int


def get_shared_vosk_model(model_dir: Path | None = None):
    """
    Return a shared cached vosk.Model instance so wake-word and command recognition
    do not duplicate ~70 MB of acoustic/language model state in memory.
    """
    if vosk is None:
        raise RuntimeError("Vosk speech recognition library is not installed.")

    target_dir = (model_dir or DEFAULT_VOSK_MODEL_DIR).resolve()
    with _MODEL_CACHE_LOCK:
        cached = _CACHED_MODELS.get(target_dir)
        if cached is not None:
            return cached
        vosk.SetLogLevel(-1)
        model = vosk.Model(str(target_dir))
        _CACHED_MODELS[target_dir] = model
        return model


def pcm_rms_int16(chunk: bytes) -> float:
    """Compute RMS amplitude for 16-bit signed mono PCM audio bytes."""
    sample_count = len(chunk) // 2
    if sample_count <= 0:
        return 0.0
    samples = array("h")
    samples.frombytes(chunk[: sample_count * 2])
    energy = sum(sample * sample for sample in samples)
    return (energy / sample_count) ** 0.5


def select_input_stream_config(target_rate: int = SAMPLE_RATE) -> InputStreamConfig:
    """
    Select the cleanest available Windows microphone capture configuration.

    Prefers Windows WASAPI at the device's native rate/channels (avoiding legacy MME
    double-resampling) and falls back cleanly to the default input device when needed.
    """
    if sd is None:
        return InputStreamConfig(None, "unknown", "Default Microphone", target_rate, 1)

    try:
        hostapis = sd.query_hostapis()
        devices = sd.query_devices()
        for host in hostapis:
            host_name = str(host.get("name", ""))
            if "wasapi" not in host_name.lower():
                continue
            dev_idx = int(host.get("default_input_device", -1))
            if dev_idx < 0 or dev_idx >= len(devices):
                continue
            dev_info = devices[dev_idx]
            max_ch = int(dev_info.get("max_input_channels", 0))
            native_rate = int(round(float(dev_info.get("default_samplerate", target_rate))))
            dev_name = str(dev_info.get("name", "WASAPI Microphone"))
            if max_ch >= 1 and native_rate > 0:
                pref_ch = 2 if max_ch >= 2 else 1
                try:
                    sd.check_input_settings(
                        device=dev_idx,
                        samplerate=native_rate,
                        channels=pref_ch,
                        dtype="int16",
                    )
                    return InputStreamConfig(dev_idx, host_name, dev_name, native_rate, pref_ch)
                except Exception:
                    try:
                        sd.check_input_settings(
                            device=dev_idx,
                            samplerate=native_rate,
                            channels=1,
                            dtype="int16",
                        )
                        return InputStreamConfig(dev_idx, host_name, dev_name, native_rate, 1)
                    except Exception:
                        pass
    except Exception:
        pass

    # Fallback: default device trying target 16 kHz mono first, then native default rate
    dev_name = "Default Microphone"
    try:
        info = sd.query_devices(kind="input")
        if info:
            dev_name = str(info.get("name", dev_name))
    except Exception:
        info = {}

    try:
        sd.check_input_settings(samplerate=target_rate, channels=1, dtype="int16")
        return InputStreamConfig(None, "Default", dev_name, target_rate, 1)
    except Exception:
        pass

    try:
        default_rate = int(round(float(info.get("default_samplerate", target_rate))))
        if default_rate > 0:
            sd.check_input_settings(samplerate=default_rate, channels=1, dtype="int16")
            return InputStreamConfig(None, "Default", dev_name, default_rate, 1)
    except Exception:
        pass

    return InputStreamConfig(None, "Default", dev_name, target_rate, 1)


def select_input_samplerate(target_rate: int = SAMPLE_RATE) -> int:
    """Return resolved microphone capture sample rate (preferring 16 kHz compatible stream)."""
    return select_input_stream_config(target_rate).samplerate


def resample_pcm16_mono(chunk: bytes, src_rate: int, dst_rate: int = SAMPLE_RATE) -> bytes:
    """Resample signed 16-bit mono PCM audio in memory when device rate differs from 16 kHz."""
    if not chunk or src_rate <= 0 or dst_rate <= 0 or src_rate == dst_rate:
        return chunk

    in_count = len(chunk) // 2
    if in_count <= 1:
        return chunk

    src = array("h")
    src.frombytes(chunk[: in_count * 2])

    # Exact 3:1 low-pass boxcar decimation for 48 kHz -> 16 kHz (minimal aliasing)
    if src_rate == dst_rate * 3 and in_count >= 3:
        dec = array(
            "h",
            ((src[i] + src[i + 1] + src[i + 2]) // 3 for i in range(0, in_count - 2, 3)),
        )
        return dec.tobytes()

    out_count = max(1, int(round(in_count * dst_rate / src_rate)))
    ratio = (in_count - 1) / max(1, out_count - 1) if out_count > 1 else 0.0
    dst = array("h")
    for idx in range(out_count):
        pos = idx * ratio
        left = int(pos)
        right = min(left + 1, in_count - 1)
        frac = pos - left
        sample = int(round(src[left] + (src[right] - src[left]) * frac))
        dst.append(max(-32768, min(32767, sample)))
    return dst.tobytes()


def prepare_pcm16_mono_for_vosk(
    raw_chunk: bytes,
    src_rate: int,
    src_channels: int = 1,
    dst_rate: int = SAMPLE_RATE,
    apply_conditioning: bool = True,
) -> tuple[bytes, int, bool]:
    """
    Convert multi-channel/high-rate microphone PCM16 to clean 16 kHz mono PCM16.

    Performs stereo array averaging, anti-aliased 48k->16k decimation or resampling,
    DC bias subtraction, and safe gentle upward leveling for faint mic input without clipping.
    Returns (mono_16k_bytes, peak_abs_amplitude, had_clipping).
    """
    if not raw_chunk:
        return b"", 0, False

    sample_count = len(raw_chunk) // 2
    if sample_count <= 0:
        return b"", 0, False

    src = array("h")
    src.frombytes(raw_chunk[: sample_count * 2])

    if src_channels == 2 and len(src) >= 2:
        mono_arr = array(
            "h",
            ((src[i] + src[i + 1]) >> 1 for i in range(0, len(src) - 1, 2)),
        )
        mono_bytes = mono_arr.tobytes()
    elif src_channels > 2 and len(src) >= src_channels:
        mono_arr = array(
            "h",
            (
                sum(src[i : i + src_channels]) // src_channels
                for i in range(0, len(src) - src_channels + 1, src_channels)
            ),
        )
        mono_bytes = mono_arr.tobytes()
    else:
        mono_bytes = src.tobytes()

    resampled_bytes = resample_pcm16_mono(mono_bytes, src_rate, dst_rate)
    out_samples = array("h")
    out_samples.frombytes(resampled_bytes[: (len(resampled_bytes) // 2) * 2])
    if not out_samples:
        return b"", 0, False

    peak = max(abs(x) for x in out_samples)
    clipped = peak >= 32700

    if apply_conditioning:
        dc_bias = sum(out_samples) // len(out_samples)
        if abs(dc_bias) > 12:
            out_samples = array(
                "h",
                (max(-32768, min(32767, s - dc_bias)) for s in out_samples),
            )
            peak = max(abs(x) for x in out_samples)

        if QUIET_MIC_MIN_PEAK <= peak < QUIET_MIC_MAX_PEAK:
            gain = min(QUIET_MIC_MAX_GAIN, QUIET_MIC_TARGET_PEAK / peak)
            out_samples = array(
                "h",
                (max(-32768, min(32767, int(round(s * gain)))) for s in out_samples),
            )
            peak = max(abs(x) for x in out_samples)

    return out_samples.tobytes(), peak, clipped


SHORT_SPEECH_FAILURE_SPOKEN = "Sorry, I couldn't hear you. Please try again."
SHORT_SPEECH_EMPTY_SPOKEN = "Please repeat your command."


@dataclass(frozen=True)
class SpeechRecognitionResult:
    """Outcome of a single user-triggered voice listening session."""

    success: bool
    text: str = ""
    error_message: str = ""
    spoken_error_message: str = ""
    raw_text: str = ""
    confidence: float | None = None
    word_confidences: tuple[tuple[str, float], ...] = ()
    alternatives: tuple[str, ...] = ()
    grammar_text: str = ""
    grammar_confidence: float | None = None
    grammar_min_confidence: float | None = None
    audio_info: str = ""


def check_microphone_available() -> tuple[bool, str]:
    """Safely check whether a usable Windows audio input device exists."""
    if sd is None:
        return False, "Audio input library (sounddevice) is not installed."
    try:
        device_info = sd.query_devices(kind="input")
        if not device_info or int(device_info.get("max_input_channels", 0)) < 1:
            return False, "No active microphone input device was detected."
        return True, str(device_info.get("name", "Default Microphone"))
    except Exception as exc:
        return False, f"Microphone is unavailable or permission was denied: {exc}"


def is_speech_recognition_available(model_dir: Path | None = None) -> bool:
    """Return True when offline Vosk model, vosk, and sounddevice are ready."""
    target_model = model_dir or DEFAULT_VOSK_MODEL_DIR
    return (
        vosk is not None
        and sd is not None
        and target_model.exists()
        and target_model.is_dir()
    )


def _extract_partial_text(raw_json: str) -> str:
    """Extract partial text regardless of single-best or alternatives JSON layout."""
    try:
        payload = json.loads(raw_json)
    except (ValueError, TypeError):
        return ""
    if not isinstance(payload, dict):
        return ""
    partial = str(payload.get("partial", "")).strip()
    if partial:
        return partial
    alternatives = payload.get("alternatives")
    if isinstance(alternatives, list) and alternatives and isinstance(alternatives[0], dict):
        return str(alternatives[0].get("text", "")).strip()
    return ""


def _extract_segment_data(
    raw_json: str,
) -> tuple[str, tuple[tuple[str, float], ...], tuple[str, ...]]:
    """Extract transcript text, per-word confidences, and any alternative strings."""
    try:
        payload = json.loads(raw_json)
    except (ValueError, TypeError):
        return "", (), ()
    if not isinstance(payload, dict):
        return "", (), ()

    word_confs: list[tuple[str, float]] = []
    raw_words = payload.get("result")
    if isinstance(raw_words, list):
        for entry in raw_words:
            if isinstance(entry, dict) and "word" in entry and "conf" in entry:
                word = str(entry["word"]).strip().lower()
                if word:
                    word_confs.append((word, float(entry["conf"])))

    alternatives: list[str] = []
    raw_alts = payload.get("alternatives")
    if isinstance(raw_alts, list):
        for alt in raw_alts:
            if isinstance(alt, dict):
                alt_text = " ".join(str(alt.get("text", "")).strip().split())
                if alt_text and alt_text not in alternatives:
                    alternatives.append(alt_text)

    text = " ".join(str(payload.get("text", "")).strip().split())
    if not text and alternatives:
        text = alternatives[0]

    return text, tuple(word_confs), tuple(alternatives)


def _compute_confidence_stats(
    word_confs: tuple[tuple[str, float], ...],
) -> tuple[float | None, float | None]:
    """Return (mean_confidence, min_confidence) in [0.0..1.0] when Vosk word scores exist."""
    if not word_confs:
        return None, None
    scores = [conf for _word, conf in word_confs]
    return sum(scores) / len(scores), min(scores)


def _compute_average_confidence(word_confs: tuple[tuple[str, float], ...]) -> float | None:
    avg_conf, _min_conf = _compute_confidence_stats(word_confs)
    return avg_conf


class SpeechRecognitionWorker(QThread):
    """
    Background QThread capturing microphone audio in-memory and decoding offline with Vosk.

    Captures native WASAPI microphone audio when available, conditions to clean 16 kHz
    mono PCM, and runs open-vocabulary (SetWords), N-best alternatives (SetMaxAlternatives),
    and dynamic CAP AI command-grammar decoding over the single shared cached vosk.Model.
    Never records automatically in the background and never saves audio to disk.
    """

    listening_started = Signal()
    processing_started = Signal()
    partial_text = Signal(str)
    recognition_finished = Signal(object)

    def __init__(self, model_dir: Path | None = None, parent=None):
        super().__init__(parent)
        self.model_dir = model_dir or DEFAULT_VOSK_MODEL_DIR
        self._stop_requested = False

    def request_stop(self) -> None:
        """Stop listening immediately and finalize any captured speech."""
        self._stop_requested = True

    def run(self) -> None:
        if vosk is None or sd is None:
            self.recognition_finished.emit(
                SpeechRecognitionResult(
                    success=False,
                    error_message="Speech recognition dependencies are not available.",
                    spoken_error_message=SHORT_SPEECH_FAILURE_SPOKEN,
                )
            )
            return

        if not self.model_dir.exists() or not self.model_dir.is_dir():
            self.recognition_finished.emit(
                SpeechRecognitionResult(
                    success=False,
                    error_message=(
                        "Offline English speech model was not found. "
                        f"Expected folder: {self.model_dir}"
                    ),
                    spoken_error_message=SHORT_SPEECH_FAILURE_SPOKEN,
                )
            )
            return

        mic_ok, mic_info = check_microphone_available()
        if not mic_ok:
            self.recognition_finished.emit(
                SpeechRecognitionResult(
                    success=False,
                    error_message=mic_info,
                    spoken_error_message=SHORT_SPEECH_FAILURE_SPOKEN,
                )
            )
            return

        audio_queue: queue.Queue[bytes] = queue.Queue()
        stream_overflows = 0

        def _audio_callback(indata, _frames, _time_info, status) -> None:
            nonlocal stream_overflows
            if status:
                stream_overflows += 1
            if not self._stop_requested:
                audio_queue.put(bytes(indata))

        try:
            model = get_shared_vosk_model(self.model_dir)
            recognizer = vosk.KaldiRecognizer(model, SAMPLE_RATE)
            if hasattr(recognizer, "SetWords"):
                recognizer.SetWords(True)

            alt_recognizer = None
            try:
                alt_recognizer = vosk.KaldiRecognizer(model, SAMPLE_RATE)
                if hasattr(alt_recognizer, "SetMaxAlternatives"):
                    alt_recognizer.SetMaxAlternatives(MAX_ALTERNATIVES)
                else:
                    alt_recognizer = None
            except Exception:
                alt_recognizer = None

            grammar_recognizer = None
            try:
                grammar_json = build_command_grammar_json()
                grammar_recognizer = vosk.KaldiRecognizer(model, SAMPLE_RATE, grammar_json)
                if hasattr(grammar_recognizer, "SetWords"):
                    grammar_recognizer.SetWords(True)
            except TypeError:
                grammar_recognizer = None
            except Exception:
                grammar_recognizer = None

            stream_cfg = select_input_stream_config(SAMPLE_RATE)
            capture_block = max(
                512,
                int(round(BLOCK_SIZE * stream_cfg.samplerate / SAMPLE_RATE)),
            )

            recognized_parts: list[str] = []
            grammar_parts: list[str] = []
            collected_word_confs: list[tuple[str, float]] = []
            collected_grammar_confs: list[tuple[str, float]] = []
            collected_alternatives: list[str] = []
            last_partial = ""
            speech_detected_at: float | None = None
            start_time = time.monotonic()
            max_peak_amp = 0
            any_clipping = False

            stream_kwargs: dict[str, object] = {
                "samplerate": stream_cfg.samplerate,
                "blocksize": capture_block,
                "dtype": "int16",
                "channels": stream_cfg.channels,
                "callback": _audio_callback,
            }
            if stream_cfg.device is not None:
                stream_kwargs["device"] = stream_cfg.device

            with sd.RawInputStream(**stream_kwargs):
                self.listening_started.emit()

                while not self._stop_requested:
                    elapsed = time.monotonic() - start_time
                    if elapsed >= MAX_LISTEN_SECONDS:
                        break

                    try:
                        raw_chunk = audio_queue.get(timeout=0.12)
                    except queue.Empty:
                        if (
                            speech_detected_at is not None
                            and (time.monotonic() - speech_detected_at) >= SILENCE_AFTER_SPEECH_SECONDS
                        ):
                            break
                        continue

                    chunk, peak_amp, clipped = prepare_pcm16_mono_for_vosk(
                        raw_chunk,
                        src_rate=stream_cfg.samplerate,
                        src_channels=stream_cfg.channels,
                        dst_rate=SAMPLE_RATE,
                    )
                    if not chunk:
                        continue
                    max_peak_amp = max(max_peak_amp, peak_amp)
                    any_clipping = any_clipping or clipped

                    if alt_recognizer is not None and alt_recognizer.AcceptWaveform(chunk):
                        _, _, seg_alts = _extract_segment_data(alt_recognizer.Result())
                        for cand in seg_alts:
                            if cand not in collected_alternatives:
                                collected_alternatives.append(cand)

                    if grammar_recognizer is not None and grammar_recognizer.AcceptWaveform(chunk):
                        g_seg, g_words, _ = _extract_segment_data(grammar_recognizer.Result())
                        collected_grammar_confs.extend(g_words)
                        if g_seg:
                            grammar_parts.append(g_seg)

                    if recognizer.AcceptWaveform(chunk):
                        segment, seg_words, seg_alts = _extract_segment_data(recognizer.Result())
                        collected_word_confs.extend(seg_words)
                        for cand in seg_alts:
                            if cand not in collected_alternatives:
                                collected_alternatives.append(cand)
                        if segment:
                            recognized_parts.append(segment)
                            break
                    else:
                        partial = _extract_partial_text(recognizer.PartialResult())
                        if partial:
                            if partial != last_partial:
                                last_partial = partial
                                self.partial_text.emit(partial)
                            speech_detected_at = time.monotonic()
                        elif (
                            speech_detected_at is not None
                            and (time.monotonic() - speech_detected_at) >= SILENCE_AFTER_SPEECH_SECONDS
                        ):
                            break

            self.processing_started.emit()
            final_segment, final_words, final_alts = _extract_segment_data(recognizer.FinalResult())
            collected_word_confs.extend(final_words)
            for cand in final_alts:
                if cand not in collected_alternatives:
                    collected_alternatives.append(cand)
            if final_segment:
                recognized_parts.append(final_segment)

            if alt_recognizer is not None:
                _, _, alt_final_cands = _extract_segment_data(alt_recognizer.FinalResult())
                for cand in alt_final_cands:
                    if cand not in collected_alternatives:
                        collected_alternatives.append(cand)

            if grammar_recognizer is not None:
                g_final, g_final_words, _ = _extract_segment_data(grammar_recognizer.FinalResult())
                collected_grammar_confs.extend(g_final_words)
                if g_final:
                    grammar_parts.append(g_final)

            combined_text = " ".join(part for part in recognized_parts if part).strip()
            grammar_text = " ".join(part for part in grammar_parts if part).strip()
            utterance_conf, _ = _compute_confidence_stats(tuple(collected_word_confs))
            gram_avg_conf, gram_min_conf = _compute_confidence_stats(tuple(collected_grammar_confs))

            audio_summary = (
                f"{stream_cfg.hostapi_name}:{stream_cfg.device_name} "
                f"{stream_cfg.samplerate}Hz/{stream_cfg.channels}ch "
                f"peak={max_peak_amp} clip={any_clipping} overflows={stream_overflows}"
            )

            if combined_text and combined_text not in collected_alternatives:
                collected_alternatives.insert(0, combined_text)

            cleaned_tokens = [tok for tok in combined_text.lower().split() if tok != "[unk]"]
            gram_tokens = [tok for tok in grammar_text.lower().split() if tok != "[unk]"]
            if not combined_text or not cleaned_tokens:
                # Only allow grammar recovery if open decoder returned empty/[unk] on real speech
                # AND grammar scored decisively without [unk] (checked safely downstream).
                if gram_tokens and "[unk]" not in grammar_text.lower() and (gram_min_conf or 0.0) >= 0.85:
                    combined_text = grammar_text
                    utterance_conf = gram_avg_conf
                else:
                    if self._stop_requested:
                        msg = "Listening stopped. No speech was detected."
                        spoken_msg = SHORT_SPEECH_EMPTY_SPOKEN
                    else:
                        msg = "Could not recognize speech. Please speak clearly and try again."
                        spoken_msg = SHORT_SPEECH_FAILURE_SPOKEN
                    self.recognition_finished.emit(
                        SpeechRecognitionResult(
                            success=False,
                            raw_text=combined_text,
                            confidence=utterance_conf,
                            word_confidences=tuple(collected_word_confs),
                            alternatives=tuple(collected_alternatives),
                            grammar_text=grammar_text,
                            grammar_confidence=gram_avg_conf,
                            grammar_min_confidence=gram_min_conf,
                            audio_info=audio_summary,
                            error_message=msg,
                            spoken_error_message=spoken_msg,
                        )
                    )
                    return

            # Allow high-confidence grammar rescue even if noisy open-vocab confidence dipped below 0.45
            grammar_strong_candidate = bool(
                gram_tokens
                and "[unk]" not in grammar_text.lower()
                and (gram_min_conf or 0.0) >= 0.85
                and (gram_avg_conf or 0.0) >= 0.90
            )
            if (
                utterance_conf is not None
                and utterance_conf < MIN_SPEECH_CONFIDENCE
                and not grammar_strong_candidate
            ):
                self.recognition_finished.emit(
                    SpeechRecognitionResult(
                        success=False,
                        raw_text=combined_text,
                        confidence=utterance_conf,
                        word_confidences=tuple(collected_word_confs),
                        alternatives=tuple(collected_alternatives),
                        grammar_text=grammar_text,
                        grammar_confidence=gram_avg_conf,
                        grammar_min_confidence=gram_min_conf,
                        audio_info=audio_summary,
                        error_message=(
                            f"Speech was unclear ({utterance_conf:.0%} confidence). "
                            "Please speak clearly and repeat your command."
                        ),
                        spoken_error_message=SHORT_SPEECH_EMPTY_SPOKEN,
                    )
                )
                return

            self.recognition_finished.emit(
                SpeechRecognitionResult(
                    success=True,
                    text=combined_text,
                    raw_text=combined_text,
                    confidence=utterance_conf,
                    word_confidences=tuple(collected_word_confs),
                    alternatives=tuple(collected_alternatives),
                    grammar_text=grammar_text,
                    grammar_confidence=gram_avg_conf,
                    grammar_min_confidence=gram_min_conf,
                    audio_info=audio_summary,
                )
            )
        except Exception as exc:
            self.recognition_finished.emit(
                SpeechRecognitionResult(
                    success=False,
                    error_message=f"Speech recognition error: {exc}",
                    spoken_error_message=SHORT_SPEECH_FAILURE_SPOKEN,
                )
            )
