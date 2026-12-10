import hashlib
import json
from pathlib import Path

from m06_harvest_core.contracts import ProviderResponseInvalid
from m06_harvest_core.wire import OutgoingRequest, RecordedResponse


def fixture_key(request: OutgoingRequest) -> str:
    canonical = json.dumps(
        request.fixture_payload(), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    text = f"{request.method}\n{request.url}\n{canonical}"
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _string_headers(raw_headers: object) -> dict[str, str] | None:
    if not isinstance(raw_headers, dict):
        return None
    headers: dict[str, str] = {}
    for name, value in raw_headers.items():
        if not isinstance(name, str) or not isinstance(value, str):
            return None
        headers[name] = value
    return headers


def parsed_recording(data: object) -> RecordedResponse | None:
    if not isinstance(data, dict):
        return None
    status = data.get("status")
    body = data.get("body")
    headers = _string_headers(data.get("headers"))
    if isinstance(status, bool) or not isinstance(status, int):
        return None
    if headers is None or not isinstance(body, str):
        return None
    return RecordedResponse(status=status, headers=headers, body=body)


class FixtureStore:
    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def path_for(self, request: OutgoingRequest) -> Path:
        return self._directory / f"{fixture_key(request)}.json"

    def read(self, request: OutgoingRequest) -> RecordedResponse:
        path = self.path_for(request)
        if not path.is_file():
            message = f"No recorded answer for {request.method} {request.url}"
            raise ProviderResponseInvalid(message)
        message = f"Damaged recording {path.name} for {request.method} {request.url}"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as error:
            raise ProviderResponseInvalid(message) from error
        response = parsed_recording(data)
        if response is None:
            raise ProviderResponseInvalid(message)
        return response

    def write(self, request: OutgoingRequest, response: RecordedResponse) -> Path:
        path = self.path_for(request)
        path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "status": response.status,
            "headers": dict(response.headers),
            "body": response.body,
        }
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return path
