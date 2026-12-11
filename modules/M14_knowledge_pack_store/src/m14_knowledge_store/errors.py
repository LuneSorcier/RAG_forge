from m14_knowledge_store.contracts import PackStoreUnavailable


def invalid_slug(topic_slug: str) -> PackStoreUnavailable:
    return PackStoreUnavailable(f"not a valid topic slug: {topic_slug!r}")


def missing_pack(folder_name: str) -> PackStoreUnavailable:
    return PackStoreUnavailable(f"no knowledge pack named {folder_name!r}")


def other_model(recorded_model: str | None) -> PackStoreUnavailable:
    return PackStoreUnavailable(f"this pack was built with embedding model {recorded_model!r}")


def other_dimensions(recorded: str | None) -> PackStoreUnavailable:
    return PackStoreUnavailable(f"this pack was built with embedding dimensions {recorded!r}")


def invalid_dimensions(dimensions: int) -> PackStoreUnavailable:
    return PackStoreUnavailable(f"embedding dimensions must be at least 1, got {dimensions}")


def incomplete_pack(folder_name: str) -> PackStoreUnavailable:
    return PackStoreUnavailable(f"knowledge pack {folder_name!r} is missing its pack details")


def corrupt_pack(folder_name: str) -> PackStoreUnavailable:
    return PackStoreUnavailable(f"knowledge pack {folder_name!r} cannot be read")


def wrong_vector_count() -> PackStoreUnavailable:
    return PackStoreUnavailable("the embedding engine returned the wrong number of vectors")
