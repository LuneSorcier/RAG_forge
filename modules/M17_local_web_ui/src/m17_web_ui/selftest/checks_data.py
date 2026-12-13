from m15_pipeline.contracts import QueryResult
from m17_web_ui.selftest.lab import SelfTestCheck, WebLab, verdict

SEARCH_SENTENCE: str = 'A search for "hybrid search" returned at least 1 result with title and page'
SETUP_SENTENCE: str = "The setup form saved the key and never sent it back"
SETUP_TEST_KEY: str = "sk-M17-SETUP-TEST-789"
SECRET_NAME: str = "RAG_FORGE_LLM_API_KEY"
UNREACHABLE_URL: str = "http://127.0.0.1:9/v1"


def check_search(lab: WebLab) -> SelfTestCheck:
    reply = lab.post(
        "/api/search", {"topic_slug": "demo-offline-hybrid-rag", "query_text": "hybrid search"}
    )
    hits = QueryResult.model_validate_json(reply.text).hits if reply.is_success else ()
    complete = all(hit.title and hit.page_start is not None for hit in hits)
    actual = f"status={reply.status_code} has_hits={len(hits) >= 1} complete={complete}"
    return verdict(SEARCH_SENTENCE, "status=200 has_hits=True complete=True", actual)


def check_setup(lab: WebLab) -> SelfTestCheck:
    body = {
        "preset": "custom",
        "base_url": UNREACHABLE_URL,
        "model": "web-selftest-model",
        "api_key": SETUP_TEST_KEY,
    }
    saved = lab.post("/api/setup", body)
    invalid = lab.post("/api/setup", {**body, "preset": "nonexistent"})
    echoed = [saved.text, invalid.text, lab.get("/api/packs").text]
    echoed.append(lab.get("/api/build-defaults").text)
    stored = lab.context.secret(SECRET_NAME)
    stored_ok = stored is not None and stored.get_secret_value() == SETUP_TEST_KEY
    leaked = any(SETUP_TEST_KEY in text for text in echoed)
    flagged = saved.json().get("saved") if saved.is_success else None
    actual = f"saved={flagged} stored={stored_ok} key_returned={leaked}"
    return verdict(SETUP_SENTENCE, "saved=True stored=True key_returned=False", actual)
