import json
import re

from selectolax.lexbor import LexborHTMLParser as HTMLParser

PAYWALL_STRIP_SELECTORS: tuple[str, ...] = ("script", "style")
WHITESPACE_PATTERN: re.Pattern[str] = re.compile(r"\s+")
PAYWALL_STUB_MAX_WORDS: int = 1500
JSON_LD_MIME: str = "application/ld+json"
MAX_JSON_LD_CHARS: int = 200_000
MAX_JSON_LD_NODES: int = 2000
ACCESSIBLE_FOR_FREE_KEY: str = "isaccessibleforfree"
PAYWALL_PHRASES: tuple[str, ...] = (
    "buy this article",
    "access through your institution",
    "log in via an institution",
    "rent or buy",
    "purchase pdf",
    "buy article pdf",
    "purchase this article",
    "sign in via your institution",
    "この記事を購入",
    "論文を購入",
    "機関認証",
    "有料記事",
    "全文を読むには",
    "논문 구매",
    "기관 로그인",
    "유료 콘텐츠",
    "구독 후 이용",
    "购买本文",
    "机构登录",
    "付费阅读",
    "下载全文需要",
    "comprar este artigo",
    "acesso institucional",
    "acesse através da sua instituição",
    "comprar este artículo",
    "acceso institucional",
    "iniciar sesión a través de su institución",
    "acheter cet article",
    "accès institutionnel",
    "connectez-vous via votre institution",
    "diesen artikel kaufen",
    "institutioneller zugang",
    "über ihre institution anmelden",
)


def _normalize_for_match(text: str) -> str:
    return WHITESPACE_PATTERN.sub(" ", text).strip().casefold()


def _visible_html_text(html_text: str) -> str:
    tree = HTMLParser(html_text)
    for selector in PAYWALL_STRIP_SELECTORS:
        for node in tree.css(selector):
            node.decompose()
    return tree.text(separator=" ")


def _is_false_flag(value: object) -> bool:
    if value is False:
        return True
    return isinstance(value, str) and value.strip().casefold() == "false"


def _inspect_json_ld_dict(mapping: dict[object, object], stack: list[object]) -> bool:
    for key, value in mapping.items():
        if (
            isinstance(key, str)
            and key.casefold() == ACCESSIBLE_FOR_FREE_KEY
            and _is_false_flag(value)
        ):
            return True
        if isinstance(value, (dict, list)):
            stack.append(value)
    return False


def _object_marks_paywall(root: object) -> bool:
    stack: list[object] = [root]
    visited = 0
    while stack and visited < MAX_JSON_LD_NODES:
        current = stack.pop()
        visited += 1
        if isinstance(current, dict):
            if _inspect_json_ld_dict(current, stack):
                return True
        elif isinstance(current, list):
            stack.extend(item for item in current if isinstance(item, (dict, list)))
    return False


def _has_paywalled_json_ld(html_text: str) -> bool:
    tree = HTMLParser(html_text)
    for node in tree.css("script[type]"):
        raw_type = node.attributes.get("type") or ""
        mime = raw_type.split(";", maxsplit=1)[0].strip().lower()
        if mime != JSON_LD_MIME:
            continue
        raw_body = node.text(separator="").strip()
        if not raw_body or len(raw_body) > MAX_JSON_LD_CHARS:
            continue
        try:
            parsed: object = json.loads(raw_body)
        except (ValueError, TypeError, RecursionError):
            continue
        if _object_marks_paywall(parsed):
            return True
    return False


def is_academic_paywall_stub(html_text: str, extracted_markdown: str) -> bool:
    if len(extracted_markdown.split()) >= PAYWALL_STUB_MAX_WORDS:
        return False
    if _has_paywalled_json_ld(html_text):
        return True
    combined = (
        f"{_normalize_for_match(extracted_markdown)} "
        f"{_normalize_for_match(_visible_html_text(html_text))}"
    )
    return any(phrase in combined for phrase in PAYWALL_PHRASES)
