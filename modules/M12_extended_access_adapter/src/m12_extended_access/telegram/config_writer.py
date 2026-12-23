import io
import secrets
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap
from ruamel.yaml.error import YAMLError

from m12_extended_access.contracts import DEFAULT_MIRRORS_FILE
from m12_extended_access.telegram.models import (
    TelegramSettings,
    TelegramSourceError,
    Unconfigured,
)

CONFIG_FOLDER: str = "config"
EXTENDED_CONFIG_FILENAME: str = "extended_sources_config.yaml"
EXTENDED_EXAMPLE_FILENAME: str = "extended_sources_config.example.yaml"
SELECTORS_LOCAL_FILENAME: str = "selectors.local.yaml"
TELEGRAM_SOURCE_KEY: str = "telegram_docs"
DEFAULT_SCHEMA_VERSION: str = "1.0"
DEFAULT_MIN_DELAY: float = 3.0
DEFAULT_MAX_DELAY: float = 7.0
DEFAULT_HEALTH_TIMEOUT: int = 10
DEFAULT_HANDOFF_TIMEOUT: int = 300


def _write_text_atomically(target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f"{target.name}.{secrets.token_hex(4)}.tmp")
    try:
        temporary.write_bytes(text.encode("utf-8"))
        temporary.replace(target)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def _yaml_engine() -> YAML:
    yaml = YAML(typ="rt", pure=True)
    yaml.default_flow_style = False
    return yaml


def _load_commented_map(path: Path, yaml: YAML) -> CommentedMap:
    if not path.is_file():
        return CommentedMap()
    try:
        raw_text = path.read_text(encoding="utf-8-sig")
        loaded = yaml.load(raw_text)
    except (OSError, UnicodeDecodeError, YAMLError) as exc:
        msg = f"Failed to read YAML config file {path.name}"
        raise TelegramSourceError(msg) from exc
    if loaded is None:
        return CommentedMap()
    if not isinstance(loaded, CommentedMap):
        msg = f"YAML config file {path.name} must contain a top-level mapping"
        raise TelegramSourceError(msg)
    return loaded


def _seed_extended_document(config_dir: Path, yaml: YAML) -> CommentedMap:
    target_path = config_dir / EXTENDED_CONFIG_FILENAME
    if target_path.is_file():
        document = _load_commented_map(target_path, yaml)
    else:
        example_path = config_dir / EXTENDED_EXAMPLE_FILENAME
        document = _load_commented_map(example_path, yaml)
    defaults: tuple[tuple[str, object], ...] = (
        ("schema_version", DEFAULT_SCHEMA_VERSION),
        ("enabled", False),
        (
            "request_delay_seconds",
            CommentedMap([("min", DEFAULT_MIN_DELAY), ("max", DEFAULT_MAX_DELAY)]),
        ),
        ("health_check_timeout_seconds", DEFAULT_HEALTH_TIMEOUT),
        ("human_handoff_timeout_seconds", DEFAULT_HANDOFF_TIMEOUT),
        ("mirrors_file", DEFAULT_MIRRORS_FILE),
        ("sources", CommentedMap()),
    )
    for key, value in defaults:
        if key not in document:
            document[key] = value
    if not isinstance(document["sources"], CommentedMap):
        document["sources"] = CommentedMap()
    return document


def _telegram_urls(settings: TelegramSettings) -> tuple[str, tuple[str, ...]]:
    urls = tuple(f"tg://{target.handle}" for target in settings.targets if target.enabled)
    if not urls:
        return ("", ())
    return (urls[0], urls[1:])


def _build_telegram_entry(
    settings: TelegramSettings,
    primary_url: str,
    fallback_urls: tuple[str, ...],
) -> CommentedMap:
    entry = CommentedMap()
    entry["enabled"] = settings.enabled
    entry["adapter"] = TELEGRAM_SOURCE_KEY
    entry["base_url"] = primary_url
    entry["fallback_urls"] = list(fallback_urls)
    entry["supported_identifiers"] = list(settings.supported_identifiers)
    entry["best_effort"] = settings.best_effort
    return entry


def _dump_yaml(yaml: YAML, document: CommentedMap) -> str:
    buffer = io.StringIO()
    yaml.dump(document, buffer)
    return buffer.getvalue()


def ensure_selectors_local_stanza(repo_root: Path) -> Path:
    yaml = _yaml_engine()
    target = repo_root.resolve() / CONFIG_FOLDER / SELECTORS_LOCAL_FILENAME
    document = _load_commented_map(target, yaml)
    adapters = document.get("adapters")
    if not isinstance(adapters, CommentedMap):
        adapters = CommentedMap()
        document["adapters"] = adapters
    stanza = CommentedMap()
    stanza.fa.set_flow_style()
    adapters[TELEGRAM_SOURCE_KEY] = stanza
    _write_text_atomically(target, _dump_yaml(yaml, document))
    return target


def sync_extended_sources_config(repo_root: Path, settings: TelegramSettings) -> Path:
    yaml = _yaml_engine()
    config_dir = repo_root.resolve() / CONFIG_FOLDER
    primary_url, fallback_urls = _telegram_urls(settings)
    if settings.enabled and not primary_url:
        msg = "Cannot enable telegram_docs without at least one enabled Telegram target"
        raise Unconfigured(msg)
    document = _seed_extended_document(config_dir, yaml)
    sources = document["sources"]
    if settings.enabled:
        for key, value in sources.items():
            if key != TELEGRAM_SOURCE_KEY and isinstance(value, CommentedMap):
                value["enabled"] = False
    sources[TELEGRAM_SOURCE_KEY] = _build_telegram_entry(settings, primary_url, fallback_urls)
    any_enabled = any(
        isinstance(value, CommentedMap) and bool(value.get("enabled")) for value in sources.values()
    )
    document["enabled"] = True if settings.enabled else any_enabled
    target = config_dir / EXTENDED_CONFIG_FILENAME
    _write_text_atomically(target, _dump_yaml(yaml, document))
    ensure_selectors_local_stanza(repo_root)
    return target
