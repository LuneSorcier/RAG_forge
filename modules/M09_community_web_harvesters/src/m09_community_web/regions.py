from types import MappingProxyType

from m02_runtime.contracts import LanguageCode

STACK_EXCHANGE_LOCALIZED_SITES: MappingProxyType[LanguageCode, str] = MappingProxyType(
    {
        "pt": "pt.stackoverflow",
        "ru": "ru.stackoverflow",
        "es": "es.stackoverflow",
        "ja": "ja.stackoverflow",
    }
)
STACK_EXCHANGE_LANGUAGES: frozenset[LanguageCode] = frozenset({"en", "pt", "ru", "es", "ja"})
DDGS_DEFAULT_REGION: str = "wt-wt"
DDGS_LANGUAGE_REGIONS: MappingProxyType[LanguageCode, str] = MappingProxyType(
    {
        "en": "us-en",
        "zh": "cn-zh",
        "ru": "ru-ru",
        "de": "de-de",
        "fr": "fr-fr",
        "es": "es-es",
        "pt": "br-pt",
        "ar": "xa-ar",
        "ja": "jp-jp",
        "ko": "kr-kr",
        "pl": "pl-pl",
        "tr": "tr-tr",
        "el": "gr-el",
        "it": "it-it",
        "nl": "nl-nl",
        "id": "id-id",
        "vi": "vn-vi",
        "th": "th-th",
        "uk": "ua-uk",
        "ro": "ro-ro",
        "hu": "hu-hu",
    }
)


def sites_for_language(language: LanguageCode, english_sites: tuple[str, ...]) -> tuple[str, ...]:
    if language == "en":
        return english_sites
    localized = STACK_EXCHANGE_LOCALIZED_SITES.get(language)
    return () if localized is None else (localized,)


def ddgs_region_for(language: LanguageCode) -> str:
    return DDGS_LANGUAGE_REGIONS.get(language, DDGS_DEFAULT_REGION)
