"""Coordinator managing two-stage wake-word detection, command STT, and TTS."""

from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from modules.speech_recognition import (
    SHORT_SPEECH_FAILURE_SPOKEN,
    SpeechRecognitionResult,
    SpeechRecognitionWorker,
)
from modules.text_to_speech import TextToSpeechService
from modules.wake_word import WakeWordWorker


class VoiceAssistantController(QObject):
    """
    Coordinates CAP AI's two-stage voice pipeline with single-microphone ownership:
    Stage 1 (wake_listening) -> 'Hey CAP' -> Stage 2 (listening/processing) -> Stage 1.
    """

    state_changed = Signal(str)
    partial_transcript = Signal(str)
    transcript_ready = Signal(str)
    recognition_result_ready = Signal(object)
    voice_error = Signal(str)
    voice_error_with_speech = Signal(str, str)
    speaking_changed = Signal(bool)
    wake_word_activated = Signal()
    wake_status_changed = Signal(str)

    def __init__(
        self,
        worker_factory: Callable[[], SpeechRecognitionWorker] | None = None,
        wake_worker_factory: Callable[[], WakeWordWorker] | None = None,
        tts_service: TextToSpeechService | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self._worker_factory = worker_factory or (lambda: SpeechRecognitionWorker(parent=self))
        self._wake_worker_factory = wake_worker_factory or (lambda: WakeWordWorker(parent=self))
        self.tts = tts_service or TextToSpeechService(parent=self)
        self._speech_worker: SpeechRecognitionWorker | None = None
        self._wake_worker: WakeWordWorker | None = None
        self._state = "idle"
        self._voice_output_enabled = True
        self._wake_word_enabled = False
        self._shutting_down = False
        self.last_recognition_result: SpeechRecognitionResult | None = None

        self.tts.speaking_started.connect(self._on_tts_started)
        self.tts.speaking_finished.connect(self._on_tts_finished)
        self.tts.tts_error.connect(self.voice_error.emit)

    def is_listening(self) -> bool:
        """Return True while active Stage 2 command listening/processing is running."""
        return self._speech_worker is not None and self._speech_worker.isRunning()

    def is_wake_listening(self) -> bool:
        """Return True while Stage 1 passive 'Hey CAP' wake-word listening is active."""
        return self._wake_worker is not None and self._wake_worker.isRunning()

    def is_wake_word_enabled(self) -> bool:
        """Return True if background 'Hey CAP' wake-word mode is enabled."""
        return self._wake_word_enabled

    def is_speaking(self) -> bool:
        """Return True while TTS playback is active."""
        return self.tts.is_speaking()

    def set_voice_output_enabled(self, enabled: bool) -> None:
        """Enable or mute spoken TTS replies."""
        self._voice_output_enabled = enabled
        if not enabled:
            self.stop_speaking()

    def set_wake_word_enabled(self, enabled: bool) -> None:
        """Enable or disable Stage 1 offline 'Hey CAP' wake-word listening."""
        self._wake_word_enabled = bool(enabled)
        if self._shutting_down:
            return
        if self._wake_word_enabled:
            self._resume_wake_word_if_ready()
        else:
            self._stop_wake_worker()
            if not self.is_listening() and not self.is_speaking():
                self._set_state("idle")
            self.wake_status_changed.emit("Disabled")

    def toggle_listening(self) -> None:
        """Start Stage 2 command listening on first click, or stop listening if active."""
        if self.is_listening():
            self.stop_listening()
            return
        self.start_listening()

    def start_listening(self) -> None:
        """Start Stage 2 microphone command listening (releasing wake-word stream first)."""
        if self.is_listening() or self._shutting_down:
            return

        # Enforce single-microphone ownership: stop TTS and release Stage 1 wake stream first
        self.stop_speaking()
        self._stop_wake_worker()

        worker = self._worker_factory()
        self._speech_worker = worker
        worker.listening_started.connect(lambda: self._set_state("listening"))
        worker.processing_started.connect(lambda: self._set_state("processing"))
        worker.partial_text.connect(self.partial_transcript.emit)
        worker.recognition_finished.connect(self._on_recognition_finished)

        self._set_state("listening")
        worker.start()

    def stop_listening(self) -> None:
        """Request immediate stop of active Stage 2 command listening."""
        if self._speech_worker is not None and self._speech_worker.isRunning():
            self._set_state("processing")
            self._speech_worker.request_stop()

    def speak_response(self, text: str) -> bool:
        """Speak an assistant response if voice output is enabled."""
        if not self._voice_output_enabled:
            return False
        return self.tts.speak(text)

    def stop_speaking(self) -> None:
        """Immediately stop any active TTS playback."""
        self.tts.stop()

    def stop_active_interaction(self) -> None:
        """Stop active TTS or Stage 2 command listening without disabling wake-word mode."""
        self.stop_speaking()
        if self._speech_worker is not None:
            self._speech_worker.request_stop()
            self._speech_worker.wait(2000)
            self._speech_worker.deleteLater()
            self._speech_worker = None
        if self._wake_word_enabled and not self._shutting_down:
            self._resume_wake_word_if_ready()
        else:
            self._set_state("idle")

    def shutdown(self) -> None:
        """Cleanly stop TTS, Stage 2 speech worker, and Stage 1 wake-word worker."""
        self._shutting_down = True
        self.stop_speaking()
        self._stop_wake_worker()
        if self._speech_worker is not None:
            self._speech_worker.request_stop()
            self._speech_worker.wait(2000)
            self._speech_worker.deleteLater()
            self._speech_worker = None
        self._set_state("idle")
        self.wake_status_changed.emit("Stopped")

    def _start_wake_worker(self) -> None:
        if (
            self._shutting_down
            or not self._wake_word_enabled
            or self.is_listening()
            or self.is_speaking()
            or self.is_wake_listening()
        ):
            return

        worker = self._wake_worker_factory()
        self._wake_worker = worker
        worker.wake_listening_started.connect(self._on_wake_started)
        worker.wake_word_detected.connect(self._on_wake_detected)
        worker.wake_error.connect(self._on_wake_error)
        worker.start()

    def _stop_wake_worker(self) -> None:
        if self._wake_worker is not None:
            self._wake_worker.request_stop()
            self._wake_worker.wait(2000)
            self._wake_worker.deleteLater()
            self._wake_worker = None

    def _resume_wake_word_if_ready(self) -> None:
        if self._wake_word_enabled and not self._shutting_down and not self.is_listening() and not self.is_speaking():
            self._start_wake_worker()

    def _set_state(self, new_state: str) -> None:
        self._state = new_state
        self.state_changed.emit(new_state)

    def _on_wake_started(self) -> None:
        self._set_state("wake_listening")
        self.wake_status_changed.emit('Listening for "Hey CAP"')

    def _on_wake_detected(self) -> None:
        if self._wake_worker is not None:
            self._wake_worker.wait(1000)
            self._wake_worker.deleteLater()
            self._wake_worker = None
        self.wake_status_changed.emit('Activated by "Hey CAP"')
        self.wake_word_activated.emit()
        self.start_listening()

    def _on_wake_error(self, message: str) -> None:
        if self._wake_worker is not None:
            self._wake_worker.wait(500)
            self._wake_worker.deleteLater()
            self._wake_worker = None
        self._set_state("idle")
        self.wake_status_changed.emit("Wake Word Unavailable")
        self.voice_error.emit(message)
        self.voice_error_with_speech.emit(message, SHORT_SPEECH_FAILURE_SPOKEN)

    def _on_recognition_finished(self, result: SpeechRecognitionResult) -> None:
        if self._speech_worker is not None:
            self._speech_worker.wait(500)
            self._speech_worker.deleteLater()
            self._speech_worker = None

        self.last_recognition_result = result
        self._set_state("idle")
        if result.success and result.text:
            self.transcript_ready.emit(result.text)
            self.recognition_result_ready.emit(result)
        elif result.error_message:
            spoken = result.spoken_error_message or SHORT_SPEECH_FAILURE_SPOKEN
            self.voice_error.emit(result.error_message)
            self.voice_error_with_speech.emit(result.error_message, spoken)

        if self._wake_word_enabled and not self._shutting_down and not self.is_speaking():
            QTimer.singleShot(250, self._resume_wake_word_if_ready)

    def _on_tts_started(self) -> None:
        self._stop_wake_worker()
        self.speaking_changed.emit(True)
        if not self.is_listening():
            self._set_state("speaking")

    def _on_tts_finished(self) -> None:
        self.speaking_changed.emit(False)
        if not self.is_listening():
            self._set_state("idle")
            if self._wake_word_enabled and not self._shutting_down:
                QTimer.singleShot(350, self._resume_wake_word_if_ready)
