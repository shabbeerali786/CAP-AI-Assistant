"""Coordinator combining offline speech recognition and TTS for CAP AI."""

from typing import Callable

from PySide6.QtCore import QObject, Signal

from modules.speech_recognition import SpeechRecognitionResult, SpeechRecognitionWorker
from modules.text_to_speech import TextToSpeechService


class VoiceAssistantController(QObject):
    """Coordinates user-initiated listening, transcript delivery, and spoken replies."""

    state_changed = Signal(str)
    partial_transcript = Signal(str)
    transcript_ready = Signal(str)
    voice_error = Signal(str)
    speaking_changed = Signal(bool)

    def __init__(
        self,
        worker_factory: Callable[[], SpeechRecognitionWorker] | None = None,
        tts_service: TextToSpeechService | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self._worker_factory = worker_factory or (lambda: SpeechRecognitionWorker(parent=self))
        self.tts = tts_service or TextToSpeechService(parent=self)
        self._speech_worker: SpeechRecognitionWorker | None = None
        self._state = "idle"
        self._voice_output_enabled = True

        self.tts.speaking_started.connect(self._on_tts_started)
        self.tts.speaking_finished.connect(self._on_tts_finished)
        self.tts.tts_error.connect(self.voice_error.emit)

    def is_listening(self) -> bool:
        """Return True while microphone listening/processing is active."""
        return self._speech_worker is not None and self._speech_worker.isRunning()

    def is_speaking(self) -> bool:
        """Return True while TTS playback is active."""
        return self.tts.is_speaking()

    def set_voice_output_enabled(self, enabled: bool) -> None:
        """Enable or mute spoken TTS replies."""
        self._voice_output_enabled = enabled
        if not enabled:
            self.stop_speaking()

    def toggle_listening(self) -> None:
        """Start listening on first click, or stop listening if already active."""
        if self.is_listening():
            self.stop_listening()
            return
        self.start_listening()

    def start_listening(self) -> None:
        """Start a single user-initiated microphone listening session."""
        if self.is_listening():
            return

        # Stop TTS before opening microphone so assistant speech is not captured
        self.stop_speaking()

        worker = self._worker_factory()
        self._speech_worker = worker
        worker.listening_started.connect(lambda: self._set_state("listening"))
        worker.processing_started.connect(lambda: self._set_state("processing"))
        worker.partial_text.connect(self.partial_transcript.emit)
        worker.recognition_finished.connect(self._on_recognition_finished)

        self._set_state("listening")
        worker.start()

    def stop_listening(self) -> None:
        """Request immediate stop of active microphone listening."""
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

    def shutdown(self) -> None:
        """Cleanly stop TTS and wait for any active speech worker thread."""
        self.stop_speaking()
        if self._speech_worker is not None:
            self._speech_worker.request_stop()
            self._speech_worker.wait(2000)
            self._speech_worker.deleteLater()
            self._speech_worker = None
        self._set_state("idle")

    def _set_state(self, new_state: str) -> None:
        self._state = new_state
        self.state_changed.emit(new_state)

    def _on_recognition_finished(self, result: SpeechRecognitionResult) -> None:
        if self._speech_worker is not None:
            self._speech_worker.wait(500)
            self._speech_worker.deleteLater()
            self._speech_worker = None

        self._set_state("idle")
        if result.success and result.text:
            self.transcript_ready.emit(result.text)
        elif result.error_message:
            self.voice_error.emit(result.error_message)

    def _on_tts_started(self) -> None:
        self.speaking_changed.emit(True)
        if not self.is_listening():
            self._set_state("speaking")

    def _on_tts_finished(self) -> None:
        self.speaking_changed.emit(False)
        if not self.is_listening():
            self._set_state("idle")
