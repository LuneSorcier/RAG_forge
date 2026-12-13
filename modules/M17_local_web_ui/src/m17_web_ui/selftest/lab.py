import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass

import httpx
from pydantic import BaseModel, TypeAdapter

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import JsonValue
from m15_pipeline.contracts import HandoffRequested, PipelineEvent, RunFinished, SourceStarted
from m17_web_ui.app import assemble_app
from m17_web_ui.contracts import AUTH_HEADER_NAME, AUTH_QUERY_NAME, WebBuildJobResponse
from m17_web_ui.server import background_server, bind_listener

SELF_TEST_TOKEN: str = "selftest-token-0123456789abcdef"
READ_TIMEOUT_SECONDS: float = 90.0
STREAM_DEADLINE_SECONDS: float = 240.0

type EventHook = Callable[[PipelineEvent], None]
type JsonBody = Mapping[str, JsonValue]


class SelfTestCheck(BaseModel, frozen=True, extra="forbid"):
    sentence: str
    passed: bool
    expected: str
    actual: str


class StatusFrame(BaseModel, frozen=True, extra="forbid"):
    status: str


def verdict(sentence: str, expected: str, actual: str) -> SelfTestCheck:
    return SelfTestCheck(
        sentence=sentence, passed=actual == expected, expected=expected, actual=actual
    )


@dataclass(frozen=True)
class StreamRecord:
    events: tuple[PipelineEvent, ...]
    final_status: str

    def started_numbers(self) -> tuple[int, ...]:
        return tuple(event.number for event in self.events if isinstance(event, SourceStarted))

    def finished(self) -> RunFinished | None:
        found = [event for event in self.events if isinstance(event, RunFinished)]
        return found[-1] if found else None

    def peak_raw_files(self) -> int:
        return max((event.staging_files_active for event in self.events), default=0)


def _decode_event(data: str) -> PipelineEvent:
    return TypeAdapter(PipelineEvent).validate_json(data)


class WebLab:
    def __init__(self, context: RuntimeContext, client: httpx.Client, bound_host: str) -> None:
        self.context = context
        self.client = client
        self.bound_host = bound_host
        self.port = int(client.base_url.port or 0)

    def post(
        self, path: str, body: JsonBody | None = None, headers: dict[str, str] | None = None
    ) -> httpx.Response:
        sent = {AUTH_HEADER_NAME: SELF_TEST_TOKEN, **(headers or {})}
        return self.client.post(path, json=body or {}, headers=sent)

    def get(self, path: str, headers: dict[str, str] | None = None) -> httpx.Response:
        return self.client.get(path, headers={AUTH_HEADER_NAME: SELF_TEST_TOKEN, **(headers or {})})

    def job_from(self, reply: httpx.Response) -> WebBuildJobResponse:
        return WebBuildJobResponse.model_validate_json(reply.text)

    def start(self, body: JsonBody) -> WebBuildJobResponse:
        reply = self.post("/api/builds", body)
        reply.raise_for_status()
        return self.job_from(reply)

    def follow(self, job: WebBuildJobResponse, on_event: EventHook | None = None) -> StreamRecord:
        events: list[PipelineEvent] = []
        final_status = "stream_ended_without_status"
        deadline = time.monotonic() + STREAM_DEADLINE_SECONDS
        params = {AUTH_QUERY_NAME: SELF_TEST_TOKEN}
        name = ""
        with self.client.stream("GET", job.events_url, params=params) as response:
            for line in response.iter_lines():
                if time.monotonic() > deadline:
                    final_status = "stream_deadline_exceeded"
                    break
                if line.startswith("event:"):
                    name = line.removeprefix("event:").strip()
                elif line.startswith("data:") and name == "job_status":
                    final_status = StatusFrame.model_validate_json(line[5:].strip()).status
                elif line.startswith("data:"):
                    event = _decode_event(line[5:].strip())
                    events.append(event)
                    if on_event is not None:
                        on_event(event)
        return StreamRecord(tuple(events), final_status)

    def answer_handoff(self, event: PipelineEvent, action: str) -> int:
        if not isinstance(event, HandoffRequested):
            return 0
        path = f"/api/handoffs/{event.notice.handoff_id}"
        return self.post(path, {"action": action}).status_code


@contextmanager
def open_web_lab(context: RuntimeContext) -> Iterator[WebLab]:
    app = assemble_app(context, SELF_TEST_TOKEN)
    listener = bind_listener(0, 0)
    bound_host = str(listener.getsockname()[0])
    with background_server(app, listener) as port:
        timeout = httpx.Timeout(READ_TIMEOUT_SECONDS)
        base_url = f"http://127.0.0.1:{port}"
        with httpx.Client(base_url=base_url, timeout=timeout, trust_env=False) as client:
            yield WebLab(context, client, bound_host)
