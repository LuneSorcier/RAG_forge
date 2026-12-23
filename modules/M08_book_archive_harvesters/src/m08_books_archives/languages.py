import re
from types import MappingProxyType

from m02_runtime.contracts import LanguageCode

MARC21_LANGUAGE_CODES: MappingProxyType[LanguageCode, str] = MappingProxyType(
    {
        "en": "eng",
        "zh": "chi",
        "ru": "rus",
        "de": "ger",
        "fr": "fre",
        "es": "spa",
        "pt": "por",
        "hi": "hin",
        "bn": "ben",
        "ar": "ara",
        "ja": "jpn",
        "ko": "kor",
        "pl": "pol",
        "tr": "tur",
        "el": "gre",
        "it": "ita",
        "nl": "dut",
        "la": "lat",
        "ur": "urd",
        "ta": "tam",
        "mr": "mar",
        "id": "ind",
        "vi": "vie",
        "th": "tha",
        "tl": "tgl",
        "sw": "swa",
        "yo": "yor",
        "am": "amh",
        "ha": "hau",
        "uk": "ukr",
        "ro": "rum",
        "hu": "hun",
        "uz": "uzb",
    }
)

ENGLISH_LANGUAGE_NAMES: MappingProxyType[LanguageCode, str] = MappingProxyType(
    {
        "en": "English",
        "zh": "Chinese",
        "ru": "Russian",
        "de": "German",
        "fr": "French",
        "es": "Spanish",
        "pt": "Portuguese",
        "hi": "Hindi",
        "bn": "Bengali",
        "ar": "Arabic",
        "ja": "Japanese",
        "ko": "Korean",
        "pl": "Polish",
        "tr": "Turkish",
        "el": "Greek",
        "it": "Italian",
        "nl": "Dutch",
        "la": "Latin",
        "ur": "Urdu",
        "ta": "Tamil",
        "mr": "Marathi",
        "id": "Indonesian",
        "vi": "Vietnamese",
        "th": "Thai",
        "tl": "Tagalog",
        "sw": "Swahili",
        "yo": "Yoruba",
        "am": "Amharic",
        "ha": "Hausa",
        "uk": "Ukrainian",
        "ro": "Romanian",
        "hu": "Hungarian",
        "uz": "Uzbek",
    }
)

TERMINOLOGY_READ_ALIASES: MappingProxyType[str, LanguageCode] = MappingProxyType(
    {"zho": "zh", "deu": "de", "fra": "fr", "nld": "nl", "ell": "el", "ron": "ro"}
)


def _build_record_language_lookup() -> dict[str, LanguageCode]:
    lookup: dict[str, LanguageCode] = dict(TERMINOLOGY_READ_ALIASES)
    for code, marc in MARC21_LANGUAGE_CODES.items():
        lookup[code] = code
        lookup[marc] = code
        lookup[ENGLISH_LANGUAGE_NAMES[code].lower()] = code
    return lookup


RECORD_LANGUAGE_LOOKUP: MappingProxyType[str, LanguageCode] = MappingProxyType(
    _build_record_language_lookup()
)
BCP47_SEPARATOR_PATTERN: re.Pattern[str] = re.compile(r"[-_]")


def marc_code(language: LanguageCode) -> str:
    return MARC21_LANGUAGE_CODES[language]


def open_library_language_clause(language: LanguageCode) -> str:
    return f"language:{marc_code(language)}"


def internet_archive_language_clause(language: LanguageCode) -> str:
    return f"language:({marc_code(language)} OR {ENGLISH_LANGUAGE_NAMES[language]})"


def record_language(raw_value: str) -> LanguageCode | None:
    token = raw_value.strip().lower().rsplit("/", 1)[-1].strip()
    direct = RECORD_LANGUAGE_LOOKUP.get(token)
    if direct is not None:
        return direct
    primary = BCP47_SEPARATOR_PATTERN.split(token, maxsplit=1)[0]
    return RECORD_LANGUAGE_LOOKUP.get(primary) if primary != token else None


def resolve_record_languages(
    raw_values: tuple[str, ...], query_language: LanguageCode | None
) -> tuple[LanguageCode | None, bool]:
    resolved = [record_language(item) for item in raw_values]
    known = [item for item in resolved if item is not None]
    if query_language is not None and query_language in known:
        return (query_language, True)
    if known:
        return (known[0], True)
    if raw_values:
        return (None, True)
    return (query_language, False)
