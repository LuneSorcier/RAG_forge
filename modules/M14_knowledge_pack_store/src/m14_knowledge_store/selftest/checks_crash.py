import json
import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import override

from m04_embeddings.api import FakeEmbeddingEngine
from m04_embeddings.contracts import EmbeddingBatch, EmbeddingUsage
from m14_knowledge_store.connection import open_read_connection
from m14_knowledge_store.contracts import PackOpenRequest
from m14_knowledge_store.exports import LEDGER_FILE, MANIFEST_FILE
from m14_knowledge_store.packs import pack_dir_for
from m14_knowledge_store.records import CORPUS_FOLDER
from m14_knowledge_store.sample import build_sample_pack, sample_commit, source_b_texts
from m14_knowledge_store.selftest.lab import SelfTestCheck, SelfTestLab, make_check
from m14_knowledge_store.writer import DATABASE_FILE, writer_session

S_CRASH: str = (
    "A crash while saving a 4th source left nothing half-saved, "
    "and the exported files match the database"
)
S_CONCURRENT: str = "A second program can search while a save is running"
CRASH_SLUG: str = "m14-crash-test"
CONCURRENT_SLUG: str = "m14-concurrent-test"
SEARCH_TIMEOUT_SECONDS: float = 300.0
COUNT_QUERIES: tuple[str, ...] = (
    "SELECT count(*) FROM sources WHERE outcome = 'committed'",
    "SELECT count(*) FROM chunks",
    "SELECT count(*) FROM chunks_fts",
    "SELECT count(*) FROM chunk_vectors",
    "SELECT count(*) FROM source_markdown",
)


class SimulatedCrashError(RuntimeError):
    pass


class CrashingEngine(FakeEmbeddingEngine):
    @override
    def embed(self, texts: Sequence[str], usage: EmbeddingUsage) -> EmbeddingBatch:
        raise SimulatedCrashError


class SearchingEngine(FakeEmbeddingEngine):
    def __init__(self, app_root: Path) -> None:
        self._app_root = app_root
        self.outputs: list[str] = []

    @override
    def embed(self, texts: Sequence[str], usage: EmbeddingUsage) -> EmbeddingBatch:
        command = [
            sys.executable,
            "-m",
            "m14_knowledge_store.api",
            "search",
            "--root",
            str(self._app_root),
            "--slug",
            CONCURRENT_SLUG,
            "--query",
            "hybrid search",
        ]
        finished = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=SEARCH_TIMEOUT_SECONDS,
            env={**os.environ, "PYTHONUTF8": "1"},
        )
        self.outputs.append(f"{finished.returncode}|{finished.stdout.strip()}")
        return super().embed(texts, usage)


def _database_counts(pack_dir: Path) -> list[int]:
    connection, _ = open_read_connection(pack_dir / DATABASE_FILE)
    try:
        return [int(connection.execute(query).fetchone()[0]) for query in COUNT_QUERIES]
    finally:
        connection.close()


def _exports_match(pack_dir: Path) -> bool:
    connection, _ = open_read_connection(pack_dir / DATABASE_FILE)
    try:
        chunk_ids = [str(row[0]) for row in connection.execute("SELECT chunk_id FROM chunks")]
        corpus = {
            str(row[0])
            for row in connection.execute(
                "SELECT corpus_file FROM sources WHERE outcome = 'committed'"
            )
        }
    finally:
        connection.close()
    ledger = (pack_dir / LEDGER_FILE).read_text(encoding="utf-8").splitlines()
    ledger_ids = [str(json.loads(line)["chunk_id"]) for line in ledger]
    files = {f"{CORPUS_FOLDER}/{path.name}" for path in (pack_dir / CORPUS_FOLDER).iterdir()}
    manifest = json.loads((pack_dir / MANIFEST_FILE).read_text(encoding="utf-8"))
    return (
        sorted(ledger_ids) == sorted(chunk_ids)
        and files == corpus
        and manifest["counts"]["committed"] == len(corpus)
    )


def check_crash(lab: SelfTestLab) -> SelfTestCheck:
    build_sample_pack(lab.context, CRASH_SLUG)
    request = PackOpenRequest(topic_slug=CRASH_SLUG, canonical_title="x", brief_hash="x")
    crashed = False
    with writer_session(lab.context, request, CrashingEngine()) as writer:
        try:
            writer.commit_source(sample_commit("E", source_b_texts(), "book", with_pages=True))
        except RuntimeError:
            crashed = True
    pack_dir = pack_dir_for(lab.context, CRASH_SLUG)
    counts = _database_counts(pack_dir)
    matching = _exports_match(pack_dir)
    passed = crashed and counts == [3, 27, 27, 27, 3] and matching
    actual = f"crashed {crashed}, counts {counts}, exports match {matching}"
    expected = "crashed True, counts [3, 27, 27, 27, 3], exports match True"
    return make_check(S_CRASH, expected, actual, passed=passed)


def check_concurrent(lab: SelfTestLab) -> SelfTestCheck:
    build_sample_pack(lab.context, CONCURRENT_SLUG)
    request = PackOpenRequest(topic_slug=CONCURRENT_SLUG, canonical_title="x", brief_hash="x")
    engine = SearchingEngine(lab.app_root)
    with writer_session(lab.context, request, engine) as writer:
        receipt = writer.commit_source(
            sample_commit("F", source_b_texts(), "book", with_pages=True)
        )
    output = engine.outputs[0] if engine.outputs else "no search ran"
    code, _, payload = output.partition("|")
    titles: list[str] = []
    if code == "0":
        titles = [str(hit["source_title"]) for hit in json.loads(payload)["hits"]]
    passed = code == "0" and bool(titles) and receipt.chunk_count == len(source_b_texts())
    actual = f"search exit {code}, first {titles[:1]}, saved {receipt.chunk_count} pieces"
    return make_check(
        S_CONCURRENT, "search exit 0 with results while saving", actual, passed=passed
    )
