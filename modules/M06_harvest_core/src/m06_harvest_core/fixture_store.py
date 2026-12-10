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
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            headers = {str(name): str(value) for name, value in dict(data["headers"]).items()}
            return RecordedResponse(status=int(data["status"]), headers=headers, body=data["body"])
        except (ValueError, KeyError, TypeError) as error:
            message = f"Damaged recording {path.name} for {request.method} {request.url}"
            raise ProviderResponseInvalid(message) from error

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
