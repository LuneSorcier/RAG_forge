import json
import math
import secrets
import threading
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Self, TextIO
from urllib.parse import quote, quote_plus

from m02_runtime.contracts import Clock, LogLevel, LogPayload, LogValue, ProcessKind, RunId

REDACTED_MARK: str = "***"
RUN_ID_ATTEMPTS: int = 20


class RunLogCreationError(FileExistsError):
    @classmethod
    def for_folder(cls, folder: Path) -> Self:
        return cls(f"Could not create a new run log file in {folder}")


class RunLogSink:
    def __init__(self, log_file: Path, handle: TextIO, redactions: Iterable[str]) -> None:
        self.log_file = log_file
        self._handle: TextIO | None = handle
        self._lock = threading.Lock()
        self._redactions: tuple[str, ...] = ()
        for value in redactions:
            self.add_redaction(value)

    def add_redaction(self, value: str) -> None:
        if not value or value in self._redactions:
            return
        with self._lock:
            ordered = sorted({*self._redactions, value}, key=len, reverse=True)
            self._redactions = tuple(ordered)

    def redact(self, text: str) -> str:
        cleaned = text
        for value in self._redactions:
            cleaned = cleaned.replace(value, REDACTED_MARK)
        return cleaned

    def write_line(self, line: str) -> None:
        with self._lock:
            if self._handle is not None:
                self._handle.write(f"{line}\n")
                self._handle.flush()
                return
            with self.log_file.open("a", encoding="utf-8") as late_handle:
                late_handle.write(f"{line}\n")

    def close(self) -> None:
        with self._lock:
            if self._handle is not None:
                self._handle.close()
                self._handle = None


class RunLogger:
    def __init__(
        self,
        sink: RunLogSink,
        identity: tuple[RunId, ProcessKind, str | None],
        clock: Clock,
    ) -> None:
        self._sink = sink
        self.run_id, self.process_kind, self.job_id = identity
        self._clock = clock

    @property
    def log_file(self) -> Path:
        return self._sink.log_file

    def event(self, module_id: str, level: LogLevel, event: str, payload: LogPayload) -> None:
        record = {
            "ts_utc": self._timestamp(),
            "run_id": self.run_id,
            "job_id": None if self.job_id is None else self._sink.redact(self.job_id),
            "process": self.process_kind,
            "module_id": self._sink.redact(module_id),
            "level": level,
            "event": self._sink.redact(event),
            "payload": {
                self._sink.redact(key): self._clean_value(value) for key, value in payload.items()
            },
        }
        self._sink.write_line(json.dumps(record, ensure_ascii=False, allow_nan=False))

    def for_job(self, job_id: str) -> "RunLogger":
        return RunLogger(self._sink, (self.run_id, self.process_kind, job_id), self._clock)

    def redact_value(self, value: str) -> None:
        self._sink.add_redaction(value)

    def redact_text(self, text: str) -> str:
        return self._sink.redact(text)

    def close(self) -> None:
        self._sink.close()

    def _timestamp(self) -> str:
        moment = self._clock.now_utc().isoformat(timespec="milliseconds")
        return moment.replace("+00:00", "Z")

    def _clean_value(self, value: LogValue) -> LogValue:
        if isinstance(value, str):
            return self._sink.redact(value)
        if isinstance(value, float) and not math.isfinite(value):
            return str(value)
        return value


def _new_run_id(opened_at: datetime, process_kind: ProcessKind) -> RunId:
    stamp = opened_at.strftime("%Y%m%dT%H%M%SZ")
    return RunId(f"{stamp}-{process_kind}-{secrets.token_hex(2)}")


def open_run_logger(
    logs_dir: Path,
    process_kind: ProcessKind,
    clock: Clock,
    redactions: Iterable[str],
) -> RunLogger:
    opened_at = clock.now_utc()
    date_dir = logs_dir / opened_at.strftime("%Y-%m-%d")
    date_dir.mkdir(parents=True, exist_ok=True)
    for _ in range(RUN_ID_ATTEMPTS):
        run_id = _new_run_id(opened_at, process_kind)
        log_file = date_dir / f"{run_id}.jsonl"
        try:
            handle = log_file.open("x", encoding="utf-8")
        except FileExistsError:
            continue
        sink = RunLogSink(log_file, handle, redactions)
        return RunLogger(sink, (run_id, process_kind, None), clock)
    raise RunLogCreationError.for_folder(date_dir)


def redact_contact_email(logger: RunLogger, contact_email: str) -> None:
    cleaned = contact_email.strip()
    if not cleaned:
        return
    logger.redact_value(cleaned)
    logger.redact_value(quote(cleaned, safe=""))
    logger.redact_value(quote_plus(cleaned))
