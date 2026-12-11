from __future__ import annotations

from typing import TYPE_CHECKING

import rapidocr
from rapidocr import EngineType

from m13_content_extractor.ocr_catalog import (
    det_model_path,
    rec_model_path,
    resolve_script_for_language,
)

if TYPE_CHECKING:
    from pathlib import Path

    from rapidocr import RapidOCR

    from m02_runtime.contracts import LanguageCode, ScriptName


class OcrSession:
    def __init__(self, models_dir: Path) -> None:
        self._models_dir = models_dir
        self._engines: dict[ScriptName, RapidOCR] = {}

    def has_model(self, script: ScriptName) -> bool:
        det_path = det_model_path(self._models_dir)
        rec_path = rec_model_path(self._models_dir, script)
        return rec_path is not None and det_path.is_file() and rec_path.is_file()

    def recognize(self, image_bytes: bytes, script: ScriptName) -> str:
        engine = self._get_engine(script)
        if engine is None:
            return ""
        result = engine(image_bytes)
        txts = getattr(result, "txts", None)
        if not txts:
            return ""
        return "\n".join(str(line) for line in txts if str(line).strip())

    def _get_engine(self, script: ScriptName) -> RapidOCR | None:
        if script in self._engines:
            return self._engines[script]
        det_path = det_model_path(self._models_dir)
        rec_path = rec_model_path(self._models_dir, script)
        if rec_path is None or not det_path.is_file() or not rec_path.is_file():
            return None
        engine = rapidocr.RapidOCR(
            params={
                "Global.use_cls": False,
                "Global.log_level": "error",
                "Det.engine_type": EngineType.ONNXRUNTIME,
                "Det.model_path": str(det_path),
                "Rec.engine_type": EngineType.ONNXRUNTIME,
                "Rec.model_path": str(rec_path),
            }
        )
        self._engines[script] = engine
        return engine


def _non_ws_len(text: str) -> int:
    return len("".join(text.split()))


class OcrPageRunner:
    def __init__(
        self,
        session: OcrSession,
        default_script: ScriptName,
        language_hint: LanguageCode | None,
        *,
        hint_from_record: bool,
    ) -> None:
        self._session = session
        self._default_script = default_script
        self._language_hint = language_hint
        self._hint_from_record = hint_from_record
        self._chosen_script: ScriptName | None = None
        self.missing_script: ScriptName | None = None

    def can_run(self) -> bool:
        if self._chosen_script is not None:
            return True
        if self._language_hint is None:
            ok = self._session.has_model(self._default_script)
            if not ok:
                self.missing_script = self._default_script
            return ok
        hint_script, supported = resolve_script_for_language(self._language_hint)
        hint_ok = supported and self._session.has_model(hint_script)
        if self._hint_from_record:
            if not hint_ok:
                self.missing_script = hint_script
            return hint_ok
        ok = hint_ok or self._session.has_model(self._default_script)
        if not ok:
            self.missing_script = hint_script
        return ok

    def read_page(self, image_bytes: bytes) -> str:
        if self._chosen_script is not None:
            return self._session.recognize(image_bytes, self._chosen_script)
        if self._language_hint is not None and self._hint_from_record:
            return self._read_with_record_hint(image_bytes, self._language_hint)
        if self._language_hint is not None:
            return self._read_with_query_hint(image_bytes, self._language_hint)
        return self._read_with_script(image_bytes, self._default_script)

    def _read_with_script(self, image_bytes: bytes, script: ScriptName) -> str:
        if not self._session.has_model(script):
            self.missing_script = script
            return ""
        self._chosen_script = script
        return self._session.recognize(image_bytes, script)

    def _read_with_record_hint(self, image_bytes: bytes, language_hint: LanguageCode) -> str:
        script, supported = resolve_script_for_language(language_hint)
        if not supported or not self._session.has_model(script):
            self.missing_script = script
            return ""
        self._chosen_script = script
        return self._session.recognize(image_bytes, script)

    def _choose_query_hint_text(self, image_bytes: bytes, hint_script: ScriptName) -> str:
        hint_text = self._session.recognize(image_bytes, hint_script)
        default_text = self._session.recognize(image_bytes, self._default_script)
        if _non_ws_len(hint_text) >= _non_ws_len(default_text):
            self._chosen_script = hint_script
            return hint_text
        self._chosen_script = self._default_script
        return default_text

    def _read_with_query_hint(self, image_bytes: bytes, language_hint: LanguageCode) -> str:
        hint_script, supported = resolve_script_for_language(language_hint)
        hint_ok = supported and self._session.has_model(hint_script)
        default_ok = self._session.has_model(self._default_script)
        if not hint_ok and not default_ok:
            self.missing_script = hint_script
            return ""
        if hint_ok and (not default_ok or hint_script == self._default_script):
            self._chosen_script = hint_script
            return self._session.recognize(image_bytes, hint_script)
        if not hint_ok:
            self.missing_script = hint_script
            self._chosen_script = self._default_script
            return self._session.recognize(image_bytes, self._default_script)
        return self._choose_query_hint_text(image_bytes, hint_script)
