from pathlib import Path


def pytest_ignore_collect(collection_path: Path) -> bool:
    return "fixtures" in collection_path.parts
