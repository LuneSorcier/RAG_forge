import socket

from m17_web_ui.contracts import AUTH_HEADER_NAME, LOOPBACK_HOST
from m17_web_ui.selftest.lab import SelfTestCheck, WebLab, verdict

LOCAL_ONLY_SENTENCE: str = "The web page opens only from this computer, not from the network"
FOREIGN_SITE_SENTENCE: str = "A request coming from another website was refused"
FOREIGN_HOST: str = "192.168.1.20"
FOREIGN_SITE: str = "https://evil.example"


def _network_address() -> str | None:
    try:
        address = socket.gethostbyname(socket.gethostname())
    except OSError:
        return None
    return None if address.startswith("127.") else address


def _network_refused(port: int) -> bool:
    address = _network_address()
    if address is None:
        return True
    try:
        socket.create_connection((address, port), timeout=3).close()
    except OSError:
        return True
    return False


def check_local_only(lab: WebLab) -> SelfTestCheck:
    page = lab.client.get("/")
    foreign = lab.client.get("/", headers={"Host": FOREIGN_HOST})
    actual = (
        f"bound={lab.bound_host} page={page.status_code} foreign_host={foreign.status_code} "
        f"network_refused={_network_refused(lab.port)}"
    )
    expected = f"bound={LOOPBACK_HOST} page=200 foreign_host=400 network_refused=True"
    return verdict(LOCAL_ONLY_SENTENCE, expected, actual)


def check_foreign_site(lab: WebLab) -> SelfTestCheck:
    body = {"prompt": "Offline Hybrid RAG", "demo": "standard"}
    from_site = lab.post("/api/builds", body, {"Origin": FOREIGN_SITE})
    no_token = lab.client.post("/api/builds", json=body)
    wrong_token = lab.client.post("/api/builds", json=body, headers={AUTH_HEADER_NAME: "wrong"})
    stream_no_token = lab.client.get("/api/builds/build-00000000/events")
    foreign_page = lab.client.get("/", headers={"Host": "evil.example"})
    actual = (
        f"origin={from_site.status_code} no_token={no_token.status_code} "
        f"wrong_token={wrong_token.status_code} stream={stream_no_token.status_code} "
        f"host={foreign_page.status_code}"
    )
    expected = "origin=403 no_token=403 wrong_token=403 stream=403 host=400"
    return verdict(FOREIGN_SITE_SENTENCE, expected, actual)
