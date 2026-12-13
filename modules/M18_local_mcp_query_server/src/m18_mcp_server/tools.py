from typing import Literal

from m02_runtime.api import RuntimeContext
from m14_knowledge_store.api import default_engine_factory, list_packs, open_pack_reader
from m14_knowledge_store.contracts import HybridQueryRequest, PackReader
from m18_mcp_server.contracts import (
    INVALID_TOPIC_MESSAGE,
    MODULE_ID,
    SLUG_PATTERN,
    TOOL_GET_MANIFEST,
    TOOL_GET_SOURCE,
    TOOL_LIST_PACKS,
    TOOL_SEARCH_PACK,
    McpGetSourceArgs,
    McpPackArgs,
    McpSearchPackArgs,
    McpToolResult,
)
from m18_mcp_server.serializers import (
    manifest_to_json,
    pack_entries_to_json,
    pack_entry_from_summary,
    search_response_to_json,
    source_document_to_json,
)


class InvalidTopicSlugError(ValueError):
    pass


def validate_topic_slug(context: RuntimeContext, topic_slug: str) -> str:
    if SLUG_PATTERN.fullmatch(topic_slug) is None:
        raise InvalidTopicSlugError(INVALID_TOPIC_MESSAGE)
    base_dir = context.paths.knowledge_bases_dir.resolve()
    candidate = (base_dir / topic_slug).resolve()
    if (
        candidate == base_dir
        or candidate.parent != base_dir
        or not candidate.is_relative_to(base_dir)
    ):
        raise InvalidTopicSlugError(INVALID_TOPIC_MESSAGE)
    return topic_slug


def _open_validated_reader(context: RuntimeContext, topic_slug: str) -> PackReader:
    valid_slug = validate_topic_slug(context, topic_slug)
    return open_pack_reader(context, valid_slug, default_engine_factory(context))


def _failure_result(context: RuntimeContext, tool_name: str, error: Exception) -> McpToolResult:
    level: Literal["WARNING", "ERROR"] = (
        "WARNING" if isinstance(error, InvalidTopicSlugError) else "ERROR"
    )
    message = INVALID_TOPIC_MESSAGE if isinstance(error, InvalidTopicSlugError) else str(error)
    context.logger.event(
        MODULE_ID,
        level,
        "mcp_tool_failed",
        {"tool": tool_name, "error": message},
    )
    return McpToolResult(
        ok=False,
        tool_name=tool_name,
        untrusted_content=False,
        data=None,
        error_message=message,
    )


def execute_list_knowledge_packs(context: RuntimeContext) -> McpToolResult:
    try:
        entries = tuple(pack_entry_from_summary(item) for item in list_packs(context))
        context.logger.event(
            MODULE_ID,
            "INFO",
            "mcp_tool_succeeded",
            {"tool": TOOL_LIST_PACKS, "pack_count": len(entries)},
        )
        return McpToolResult(
            ok=True,
            tool_name=TOOL_LIST_PACKS,
            untrusted_content=False,
            data=pack_entries_to_json(entries),
        )
    except Exception as error:
        return _failure_result(context, TOOL_LIST_PACKS, error)


def execute_search_knowledge_pack(
    context: RuntimeContext,
    args: McpSearchPackArgs,
) -> McpToolResult:
    try:
        reader = _open_validated_reader(context, args.topic_slug)
        response = reader.search(HybridQueryRequest(query_text=args.query, top_k=args.top_k))
        context.logger.event(
            MODULE_ID,
            "INFO",
            "mcp_tool_succeeded",
            {
                "tool": TOOL_SEARCH_PACK,
                "topic_slug": args.topic_slug,
                "hits": len(response.hits),
            },
        )
        return McpToolResult(
            ok=True,
            tool_name=TOOL_SEARCH_PACK,
            untrusted_content=True,
            data=search_response_to_json(response),
        )
    except Exception as error:
        return _failure_result(context, TOOL_SEARCH_PACK, error)


def execute_get_source_document(
    context: RuntimeContext,
    args: McpGetSourceArgs,
) -> McpToolResult:
    try:
        reader = _open_validated_reader(context, args.topic_slug)
        markdown = reader.get_source_markdown(args.canonical_id)
        if markdown is None:
            message = f"source not found: {args.canonical_id}"
            context.logger.event(
                MODULE_ID,
                "WARNING",
                "mcp_tool_failed",
                {"tool": TOOL_GET_SOURCE, "topic_slug": args.topic_slug, "error": message},
            )
            return McpToolResult(
                ok=False,
                tool_name=TOOL_GET_SOURCE,
                untrusted_content=False,
                data=None,
                error_message=message,
            )
        context.logger.event(
            MODULE_ID,
            "INFO",
            "mcp_tool_succeeded",
            {"tool": TOOL_GET_SOURCE, "topic_slug": args.topic_slug},
        )
        return McpToolResult(
            ok=True,
            tool_name=TOOL_GET_SOURCE,
            untrusted_content=True,
            data=source_document_to_json(args.topic_slug, args.canonical_id, markdown),
        )
    except Exception as error:
        return _failure_result(context, TOOL_GET_SOURCE, error)


def execute_get_provenance_manifest(
    context: RuntimeContext,
    args: McpPackArgs,
) -> McpToolResult:
    try:
        reader = _open_validated_reader(context, args.topic_slug)
        manifest = reader.get_manifest()
        context.logger.event(
            MODULE_ID,
            "INFO",
            "mcp_tool_succeeded",
            {
                "tool": TOOL_GET_MANIFEST,
                "topic_slug": args.topic_slug,
                "sources": len(manifest.sources),
            },
        )
        return McpToolResult(
            ok=True,
            tool_name=TOOL_GET_MANIFEST,
            untrusted_content=False,
            data=manifest_to_json(manifest),
        )
    except Exception as error:
        return _failure_result(context, TOOL_GET_MANIFEST, error)
