"""Offline grammar-restricted 'Hey CAP' wake-word detection using Vosk and sounddevice."""

from collections import deque
import json
from pathlib import Path
import queue
import time

from PySide6.QtCore import QThread, Signal

from modules.speech_recognition import (
    BLOCK_SIZE,
    DEFAULT_VOSK_MODEL_DIR,
    SAMPLE_RATE,
    check_microphone_available,
    get_shared_vosk_model,
    pcm_rms_int16,
    prepare_pcm16_mono_for_vosk,
    sd,
    select_input_stream_config,
    vosk,
)

WAKE_PHRASE = "hey cap"
WAKE_GRAMMAR = json.dumps([WAKE_PHRASE, "[unk]"])
MIN_RMS_THRESHOLD = 160.0
MIN_WAKE_CONFIDENCE = 0.50
SILENCE_RESET_SECONDS = 1.5


def is_exact_wake_phrase(
    text: str,
    result_payload: dict | None = None,
    min_confidence: float = MIN_WAKE_CONFIDENCE,
) -> bool:
    """
    Return True ONLY when recognized text matches the exact normalized phrase 'hey cap'.

    Any other phrase (including direct commands like 'open chrome') returns False.
    When Vosk word-level confidence scores are present, verifies average confidence.
    """
    normalized = " ".join((text or "").strip().lower().split())
    if normalized != WAKE_PHRASE:
        return False

    if result_payload and isinstance(result_payload.get("result"), list):
        confs = [
            float(word["conf"])
            for word in result_payload["result"]
            if isinstance(word, dict) and "conf" in word
        ]
        if confs and (sum(confs) / len(confs)) < min_confidence:
            return False

    return True


class WakeWordWorker(QThread):
    """
    Background QThread listening offline exclusively for the exact phrase 'Hey CAP'.

    Note: Uses Vosk grammar-constrained ASR rather than a dedicated neural wake-word
    classifier; similar-sounding phrases in noisy environments may occasionally match,
    mitigated by word-confidence checking and silence RMS gating.
    Audio is processed strictly in-memory and never written to disk.
    """

    wake_listening_started = Signal()
    wake_word_detected = Signal()
    wake_error = Signal(str)

    def __init__(self, model_dir: Path | None = None, parent=None):
        super().__init__(parent)
        self.model_dir = model_dir or DEFAULT_VOSK_MODEL_DIR
        self._stop_requested = False

    def request_stop(self) -> None:
        """Stop passive wake-word listening cleanly."""
        self._stop_requested = True

    def run(self) -> None:
        if vosk is None or sd is None:
            self.wake_error.emit("Wake-word listening is unavailable: Vosk or sounddevice is missing.")
            return

        if not self.model_dir.exists() or not self.model_dir.is_dir():
            self.wake_error.emit(f"Offline speech model not found: {self.model_dir}")
            return

        mic_ok, mic_info = check_microphone_available()
        if not mic_ok:
            self.wake_error.emit(mic_info)
            return

        audio_queue: queue.Queue[bytes] = queue.Queue()

        def _audio_callback(indata, _frames, _time_info, _status) -> None:
            if not self._stop_requested:
                audio_queue.put(bytes(indata))

        detected = False
        try:
            model = get_shared_vosk_model(self.model_dir)
            recognizer = vosk.KaldiRecognizer(model, SAMPLE_RATE, WAKE_GRAMMAR)
            recognizer.SetWords(True)

            last_voice_time = time.monotonic()
            needs_reset = False
            pre_roll: deque[bytes] = deque(maxlen=3)

            stream_cfg = select_input_stream_config(SAMPLE_RATE)
            capture_block = max(
                512,
                int(round(BLOCK_SIZE * stream_cfg.samplerate / SAMPLE_RATE)),
            )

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
                self.wake_listening_started.emit()

                while not self._stop_requested:
                    try:
                        raw_chunk = audio_queue.get(timeout=0.12)
                    except queue.Empty:
                        continue

                    chunk, _, _ = prepare_pcm16_mono_for_vosk(
                        raw_chunk,
                        src_rate=stream_cfg.samplerate,
                        src_channels=stream_cfg.channels,
                        dst_rate=SAMPLE_RATE,
                    )
                    if not chunk:
                        continue
                    rms = pcm_rms_int16(chunk)
                    now = time.monotonic()
                    if rms < MIN_RMS_THRESHOLD:
                        pre_roll.append(chunk)
                        if needs_reset and (now - last_voice_time) >= SILENCE_RESET_SECONDS:
                            recognizer.Reset()
                            needs_reset = False
                        continue

                    # Flush leading consonant pre-roll once voice energy crosses threshold
                    while pre_roll:
                        recognizer.AcceptWaveform(pre_roll.popleft())

                    last_voice_time = now
                    needs_reset = True

                    if recognizer.AcceptWaveform(chunk):
                        payload = json.loads(recognizer.Result())
                        if is_exact_wake_phrase(str(payload.get("text", "")), payload):
                            detected = True
                            break
                    else:
                        partial_payload = json.loads(recognizer.PartialResult())
                        if is_exact_wake_phrase(str(partial_payload.get("partial", ""))):
                            detected = True
                            break

            # Microphone stream is guaranteed closed before emitting wake_word_detected
            if detected and not self._stop_requested:
                self.wake_word_detected.emit()
        except Exception as exc:
            if not self._stop_requested:
                self.wake_error.emit(f"Wake-word listener error: {exc}")
