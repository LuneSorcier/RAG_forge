from m14_knowledge_store.contracts import PackStoreUnavailable


def invalid_slug(topic_slug: str) -> PackStoreUnavailable:
    return PackStoreUnavailable(f"not a valid topic slug: {topic_slug!r}")


def missing_pack(folder_name: str) -> PackStoreUnavailable:
    return PackStoreUnavailable(f"no knowledge pack named {folder_name!r}")


def other_model(recorded_model: str | None) -> PackStoreUnavailable:
    return PackStoreUnavailable(f"this pack was built with embedding model {recorded_model!r}")


def wrong_vector_count() -> PackStoreUnavailable:
    return PackStoreUnavailable("the embedding engine returned the wrong number of vectors")
