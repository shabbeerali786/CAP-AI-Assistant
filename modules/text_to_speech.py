"""Windows-compatible Text-to-Speech wrapper using PySide6 QtTextToSpeech."""

from PySide6.QtCore import QObject, Signal
from PySide6.QtTextToSpeech import QTextToSpeech


class TextToSpeechService(QObject):
    """Non-blocking Windows TTS service backed by PySide6 QTextToSpeech."""

    speaking_started = Signal()
    speaking_finished = Signal()
    tts_error = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._tts: QTextToSpeech | None = None
        self._is_speaking = False
        self._init_engine()

    def _init_engine(self) -> None:
        try:
            engines = QTextToSpeech.availableEngines()
            if not engines:
                self._tts = None
                return
            engine_name = "winrt" if "winrt" in engines else ("sapi" if "sapi" in engines else engines[0])
            self._tts = QTextToSpeech(engine_name, self)
            self._tts.stateChanged.connect(self._on_state_changed)
            self._tts.errorOccurred.connect(self._on_error)
        except Exception:
            self._tts = None

    def is_available(self) -> bool:
        """Return True when a Windows TTS engine is initialized and ready."""
        return self._tts is not None and self._tts.state() != QTextToSpeech.State.Error

    def is_speaking(self) -> bool:
        """Return True while CAP AI is actively speaking."""
        return self._is_speaking

    def speak(self, text: str) -> bool:
        """Speak text asynchronously without blocking the PySide6 UI."""
        cleaned = text.strip()
        if not cleaned or self._tts is None:
            return False

        try:
            if self._is_speaking or self._tts.state() == QTextToSpeech.State.Speaking:
                self._tts.stop()
            self._tts.say(cleaned)
            return True
        except Exception as exc:
            self._is_speaking = False
            self.speaking_finished.emit()
            self.tts_error.emit(f"Text-to-speech error: {exc}")
            return False

    def stop(self) -> None:
        """Stop speaking immediately."""
        if self._tts is None:
            self._is_speaking = False
            return
        try:
            self._tts.stop()
        except Exception:
            pass
        if self._is_speaking:
            self._is_speaking = False
            self.speaking_finished.emit()

    def _on_state_changed(self, state: QTextToSpeech.State) -> None:
        if state == QTextToSpeech.State.Speaking:
            if not self._is_speaking:
                self._is_speaking = True
                self.speaking_started.emit()
        else:
            if self._is_speaking:
                self._is_speaking = False
                self.speaking_finished.emit()

    def _on_error(self, _reason, message: str) -> None:
        self._is_speaking = False
        self.speaking_finished.emit()
        self.tts_error.emit(f"Text-to-speech error: {message or 'Playback failed.'}")
