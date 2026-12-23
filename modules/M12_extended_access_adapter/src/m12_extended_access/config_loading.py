from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from m02_runtime.api import RuntimeContext
from m02_runtime.contracts import ConfigInvalid, JsonValue
from m11_staging_guard.contracts import AcquisitionTarget
from m12_extended_access.contracts import (
    MODULE_ID,
    AdapterSelectors,
    ExtendedSourceEntry,
    ExtendedSourcesConfig,
    SelectorManifest,
)

PLACEHOLDER_MARK: str = "<"
DOWNLOAD_LINK_KEY: str = "download_link"
ADAPTERS_KEY: str = "adapters"
TELEGRAM_ADAPTER_NAME: str = "telegram_docs"


@dataclass(frozen=True)
class SelectorLookup:
    selectors: AdapterSelectors | None
    warning_message: str | None


def load_sources_config(context: RuntimeContext) -> ExtendedSourcesConfig | None:
    return context.read_config_file(
        context.paths.extended_sources_config_file, ExtendedSourcesConfig
    )


def source_is_configured(entry: ExtendedSourceEntry) -> bool:
    address = entry.base_url.strip()
    return entry.enabled and bool(address) and PLACEHOLDER_MARK not in address


def active_sources(config: ExtendedSourcesConfig | None) -> dict[str, ExtendedSourceEntry]:
    if config is None or not config.enabled:
        return {}
    return {name: entry for name, entry in config.sources.items() if source_is_configured(entry)}


def has_browser_sources(config: ExtendedSourcesConfig | None) -> bool:
    return any(entry.adapter != TELEGRAM_ADAPTER_NAME for entry in active_sources(config).values())


def requires_browser_sources(context: RuntimeContext) -> bool:
    return has_browser_sources(load_sources_config(context))


def only_non_browser_sources(context: RuntimeContext) -> bool:
    active = active_sources(load_sources_config(context))
    return bool(active) and all(entry.adapter == TELEGRAM_ADAPTER_NAME for entry in active.values())


def extended_access_configured(context: RuntimeContext) -> bool:
    configured = bool(active_sources(load_sources_config(context)))
    context.logger.event(MODULE_ID, "INFO", "extended_access_checked", {"configured": configured})
    return configured


def _deep_merge(base: dict[str, JsonValue], overlay: dict[str, JsonValue]) -> dict[str, JsonValue]:
    merged = dict(base)
    for key, value in overlay.items():
        current = merged.get(key)
        if isinstance(current, dict) and isinstance(value, dict):
            merged[key] = _deep_merge(current, value)
        else:
            merged[key] = value
    return merged


def load_selector_mapping(context: RuntimeContext) -> dict[str, JsonValue]:
    base = context.read_config_mapping(context.paths.selectors_manifest_file) or {}
    overlay = context.read_config_mapping(context.paths.selectors_local_file) or {}
    return _deep_merge(base, overlay)


def lookup_adapter(merged: dict[str, JsonValue], adapter_name: str) -> SelectorLookup:
    adapters = merged.get(ADAPTERS_KEY)
    block = adapters.get(adapter_name) if isinstance(adapters, dict) else None
    if not isinstance(block, dict):
        return SelectorLookup(None, f"selectors.yaml: adapter {adapter_name} not found")
    raw_link = block.get(DOWNLOAD_LINK_KEY)
    if raw_link is None or (isinstance(raw_link, str) and not raw_link.strip()):
        return SelectorLookup(None, f"selectors.yaml: adapter {adapter_name} has no download_link")
    try:
        manifest = SelectorManifest.model_validate({**merged, ADAPTERS_KEY: {adapter_name: block}})
    except ValidationError as error:
        raise ConfigInvalid.for_problem("selectors", adapter_name, str(error)) from error
    return SelectorLookup(manifest.adapters[adapter_name], None)


def _mirrors_path(context: RuntimeContext, config: ExtendedSourcesConfig) -> Path:
    if "mirrors_file" not in config.model_fields_set:
        return context.paths.extended_sources_mirrors_file
    return Path(config.mirrors_file)


def load_mirror_urls(context: RuntimeContext, config: ExtendedSourcesConfig) -> tuple[str, ...]:
    text = context.read_config_text(_mirrors_path(context, config)) or ""
    lines = (line.strip() for line in text.splitlines())
    return tuple(line for line in lines if line and not line.startswith("#"))


def endpoint_order(entry: ExtendedSourceEntry, mirrors: tuple[str, ...]) -> tuple[str, ...]:
    extra = () if entry.adapter == TELEGRAM_ADAPTER_NAME else mirrors
    ordered: list[str] = []
    for address in (entry.base_url, *entry.fallback_urls, *extra):
        cleaned = address.strip()
        if cleaned and PLACEHOLDER_MARK not in cleaned and cleaned not in ordered:
            ordered.append(cleaned)
    return tuple(ordered)


def identifiers_for(entry: ExtendedSourceEntry, target: AcquisitionTarget) -> tuple[str, ...]:
    values = {"doi": target.doi, "isbn": target.isbn, "title": target.title}
    ordered: list[str] = []
    for kind in entry.supported_identifiers:
        raw = values[kind]
        cleaned = raw.strip() if raw is not None else ""
        if cleaned and cleaned not in ordered:
            ordered.append(cleaned)
    return tuple(ordered)


def identifier_for(entry: ExtendedSourceEntry, target: AcquisitionTarget) -> str | None:
    found = identifiers_for(entry, target)
    return found[0] if found else None
