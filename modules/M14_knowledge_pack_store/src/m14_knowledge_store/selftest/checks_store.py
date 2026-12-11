from m02_runtime.contracts import CanonicalSourceId
from m04_embeddings.api import FakeEmbeddingEngine
from m14_knowledge_store.connection import probe_capabilities
from m14_knowledge_store.contracts import (
    ChunkInput,
    PackOpenRequest,
    SourceCommitRecord,
    SourceOutcomeRecord,
)
from m14_knowledge_store.exports import LEDGER_FILE, MANIFEST_FILE
from m14_knowledge_store.packs import pack_dir_for
from m14_knowledge_store.records import CORPUS_FOLDER
from m14_knowledge_store.sample import build_sample_pack
from m14_knowledge_store.selftest.lab import (
    SAMPLE_SLUG,
    SelfTestCheck,
    SelfTestLab,
    make_check,
    sample_reader,
)
from m14_knowledge_store.writer import writer_session

S_CAPABILITIES: str = (
    "This computer's database engine supports keyword search and meaning-based search"
)
S_SAMPLE: str = (
    "3 sample sources saved: 3 Markdown files and 27 text pieces; "
    "the manifest lists 3 saved and 1 rejected"
)
S_SINGLE_FILE: str = (
    "After the pack is finished, its database is the single file index.sqlite, "
    "with no leftover temporary files beside it"
)
S_FRONT_MATTER: str = "Every corpus file starts with its title, authors, licence and link"
S_REDACTION: str = "A test cookie value and the test key appear nowhere in the manifest"
REDACTION_SLUG: str = "m14-redaction-test"
TEST_COOKIE: str = "rfcookie-7f3a9c51e2"
TEST_KEY_NAME: str = "RAG_FORGE_LLM_API_KEY"
LEFTOVER_MARKS: tuple[str, ...] = ("-journal", "-wal", "-shm", ".tmp")
FRONT_MATTER_FIELDS: tuple[str, ...] = ("title: ", "authors: ", "license_label: ", "resolved_url: ")


def check_capabilities() -> SelfTestCheck:
    capabilities = probe_capabilities()
    passed = capabilities.fts5_available and capabilities.vec_available
    actual = f"fts5={capabilities.fts5_available} vec={capabilities.vec_available}"
    if capabilities.detail:
        actual = f"{actual} ({capabilities.detail})"
    return make_check(S_CAPABILITIES, "fts5=True vec=True", actual, passed=passed)


def check_sample(lab: SelfTestLab) -> SelfTestCheck:
    summary = build_sample_pack(lab.context, SAMPLE_SLUG)
    pack_dir = pack_dir_for(lab.context, SAMPLE_SLUG)
    markdown_count = len(list((pack_dir / CORPUS_FOLDER).glob("*.md")))
    ledger_lines = (pack_dir / LEDGER_FILE).read_text(encoding="utf-8").splitlines()
    counts = sample_reader(lab.context).get_manifest().counts
    actual = (
        f"{summary.source_count} sources, {markdown_count} markdown, {len(ledger_lines)} pieces, "
        f"manifest {counts.committed} saved / {counts.rejected} rejected"
    )
    expected = "3 sources, 3 markdown, 27 pieces, manifest 3 saved / 1 rejected"
    return make_check(S_SAMPLE, expected, actual, passed=actual == expected)


def check_single_file(lab: SelfTestLab) -> SelfTestCheck:
    pack_dir = pack_dir_for(lab.context, SAMPLE_SLUG)
    names = sorted(path.relative_to(pack_dir).as_posix() for path in pack_dir.rglob("*"))
    database_files = [name for name in names if name.startswith("index.sqlite")]
    leftovers = [name for name in names if name.endswith(LEFTOVER_MARKS)]
    sealed = sample_reader(lab.context).summary().sealed
    passed = database_files == ["index.sqlite"] and not leftovers and sealed
    actual = f"database files {database_files}, leftovers {leftovers}, sealed {sealed}"
    return make_check(
        S_SINGLE_FILE, "['index.sqlite'], no leftovers, sealed", actual, passed=passed
    )


def _front_matter(text: str) -> str | None:
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---\n", 4)
    return None if end < 0 else text[4 : end + 1]


def check_front_matter(lab: SelfTestLab) -> SelfTestCheck:
    corpus_dir = pack_dir_for(lab.context, SAMPLE_SLUG) / CORPUS_FOLDER
    files = sorted(corpus_dir.glob("*.md"))
    missing: list[str] = []
    for corpus_file in files:
        block = _front_matter(corpus_file.read_text(encoding="utf-8"))
        lines = [] if block is None else block.splitlines()
        missing.extend(
            f"{corpus_file.name}:{field.strip()}"
            for field in FRONT_MATTER_FIELDS
            if not any(line.startswith(field) for line in lines)
        )
    passed = len(files) == 3 and not missing
    actual = f"{len(files)} files, missing {missing}"
    return make_check(S_FRONT_MATTER, "3 files, missing []", actual, passed=passed)


def _leaky_records(test_key: str) -> tuple[SourceCommitRecord, SourceOutcomeRecord]:
    leaky_url = (
        f"https://reader:{TEST_COOKIE}@example.org/paper.pdf"
        f"?session={TEST_COOKIE}&api_key={test_key}#{TEST_COOKIE}"
    )
    commit = SourceCommitRecord(
        canonical_id=CanonicalSourceId("doi:10.1234/redaction"),
        title="Redaction Probe",
        authors=("Probe Author",),
        publication_year=2025,
        doi="10.1234/redaction",
        isbn=None,
        arxiv_id=None,
        license_label="CC0",
        source_kind="academic_paper",
        acquisition_channel="extended_access",
        resolved_url=leaky_url,
        sha256_hex="ab" * 32,
        byte_size=10,
        verdict_code="VALID_EMBEDDED_TEXT",
        language="en",
        linked_documents=(),
        full_markdown="# Redaction Probe\n\nPlain body.\n",
        chunks=(
            ChunkInput(
                chunk_index=0, heading_path=(), page_start=1, page_end=1, text="Plain body."
            ),
        ),
    )
    outcome = SourceOutcomeRecord(
        canonical_id=CanonicalSourceId("url:redactionprobe02"),
        title="Redaction Probe Two",
        authors=(),
        source_kind="web_page",
        outcome="failed",
        reason_code="failed",
        detail=f"cookie {TEST_COOKIE} key {test_key}",
        resolved_url=leaky_url,
    )
    return commit, outcome


def check_redaction(lab: SelfTestLab) -> SelfTestCheck:
    secret = lab.context.secret(TEST_KEY_NAME)
    if secret is None:
        return make_check(S_REDACTION, "test key present", "test key missing", passed=False)
    test_key = secret.get_secret_value()
    commit, outcome = _leaky_records(test_key)
    request = PackOpenRequest(
        topic_slug=REDACTION_SLUG, canonical_title="Redaction", brief_hash="redaction"
    )
    with writer_session(lab.context, request, FakeEmbeddingEngine()) as writer:
        writer.commit_source(commit)
        writer.record_outcome(outcome)
        writer.seal()
    manifest_text = (pack_dir_for(lab.context, REDACTION_SLUG) / MANIFEST_FILE).read_text(
        encoding="utf-8"
    )
    served = sample_reader(lab.context, REDACTION_SLUG).get_manifest().model_dump_json()
    leaks = [
        label
        for label, value in (("cookie", TEST_COOKIE), ("key", test_key))
        if value in manifest_text or value in served
    ]
    return make_check(S_REDACTION, "no leaks", f"leaks {leaks}", passed=not leaks)
