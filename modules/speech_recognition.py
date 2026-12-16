"""Offline English speech recognition module using Vosk and sounddevice."""

from dataclasses import dataclass
import json
from pathlib import Path
import queue
import time

from PySide6.QtCore import QThread, Signal

try:
    import sounddevice as sd
except ImportError:
    sd = None  # type: ignore[assignment]

try:
    import vosk
except ImportError:
    vosk = None  # type: ignore[assignment]

SAMPLE_RATE = 16000
BLOCK_SIZE = 4000
MAX_LISTEN_SECONDS = 15.0
SILENCE_AFTER_SPEECH_SECONDS = 1.6

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_VOSK_MODEL_DIR = BASE_DIR / "assets" / "models" / "vosk-model-small-en-us-0.15"


@dataclass(frozen=True)
class SpeechRecognitionResult:
    """Outcome of a single user-triggered voice listening session."""

    success: bool
    text: str = ""
    error_message: str = ""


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


class SpeechRecognitionWorker(QThread):
    """
    Background QThread capturing microphone audio in-memory and decoding offline with Vosk.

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
                )
            )
            return

        mic_ok, mic_info = check_microphone_available()
        if not mic_ok:
            self.recognition_finished.emit(
                SpeechRecognitionResult(success=False, error_message=mic_info)
            )
            return

        audio_queue: queue.Queue[bytes] = queue.Queue()

        def _audio_callback(indata, _frames, _time_info, status) -> None:
            if not self._stop_requested and status is not None:
                pass
            audio_queue.put(bytes(indata))

        try:
            vosk.SetLogLevel(-1)
            model = vosk.Model(str(self.model_dir))
            recognizer = vosk.KaldiRecognizer(model, SAMPLE_RATE)

            recognized_parts: list[str] = []
            last_partial = ""
            speech_detected_at: float | None = None
            start_time = time.monotonic()

            with sd.RawInputStream(
                samplerate=SAMPLE_RATE,
                blocksize=BLOCK_SIZE,
                dtype="int16",
                channels=1,
                callback=_audio_callback,
            ):
                self.listening_started.emit()

                while not self._stop_requested:
                    elapsed = time.monotonic() - start_time
                    if elapsed >= MAX_LISTEN_SECONDS:
                        break

                    try:
                        chunk = audio_queue.get(timeout=0.15)
                    except queue.Empty:
                        if (
                            speech_detected_at is not None
                            and (time.monotonic() - speech_detected_at) >= SILENCE_AFTER_SPEECH_SECONDS
                        ):
                            break
                        continue

                    if recognizer.AcceptWaveform(chunk):
                        result_json = json.loads(recognizer.Result())
                        segment = str(result_json.get("text", "")).strip()
                        if segment:
                            recognized_parts.append(segment)
                            break
                    else:
                        partial_json = json.loads(recognizer.PartialResult())
                        partial = str(partial_json.get("partial", "")).strip()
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
            final_json = json.loads(recognizer.FinalResult())
            final_segment = str(final_json.get("text", "")).strip()
            if final_segment:
                recognized_parts.append(final_segment)

            combined_text = " ".join(part for part in recognized_parts if part).strip()
            if not combined_text:
                if self._stop_requested:
                    msg = "Listening stopped. No speech was detected."
                else:
                    msg = "Could not recognize speech. Please speak clearly and try again."
                self.recognition_finished.emit(
                    SpeechRecognitionResult(success=False, error_message=msg)
                )
                return

            self.recognition_finished.emit(
                SpeechRecognitionResult(success=True, text=combined_text)
            )
        except Exception as exc:
            self.recognition_finished.emit(
                SpeechRecognitionResult(
                    success=False,
                    error_message=f"Speech recognition error: {exc}",
                )
            )
