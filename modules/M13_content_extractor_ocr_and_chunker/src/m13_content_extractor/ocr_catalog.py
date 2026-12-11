from pathlib import Path
from types import MappingProxyType

from m02_runtime.contracts import LANGUAGE_SCRIPT, LanguageCode, ScriptName

BASE_REC_URL: str = (
    "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv5/rec/"
)
DET_MODEL_NAME: str = "ch_PP-OCRv5_det_mobile.onnx"
DET_MODEL_URL: str = (
    "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv5/det/"
    "ch_PP-OCRv5_det_mobile.onnx"
)
DET_MODEL_SHA256: str = "4d97c44a20d30a81aad087d6a396b08f786c4635742afc391f6621f5c6ae78ae"

ALL_SCRIPTS: tuple[ScriptName, ...] = (
    "latin",
    "cyrillic",
    "greek",
    "arabic",
    "devanagari",
    "bengali",
    "tamil",
    "thai",
    "ethiopic",
    "han",
    "kana",
    "hangul",
)

SCRIPT_OCR_MODELS: MappingProxyType[ScriptName, tuple[str, str]] = MappingProxyType(
    {
        "latin": (
            "latin_PP-OCRv5_rec_mobile.onnx",
            "b20bd37c168a570f583afbc8cd7925603890efbcdc000a59e22c269d160b5f5a",
        ),
        "cyrillic": (
            "cyrillic_PP-OCRv5_rec_mobile.onnx",
            "90f761b4bfcce0c8c561c0cb5c887b0971d3ec01c32164bdf7374a35b0982711",
        ),
        "greek": (
            "el_PP-OCRv5_rec_mobile.onnx",
            "b4368bccd557123c702b7549fee6cd1e94b581337d1c9b65310f109131542b7f",
        ),
        "arabic": (
            "arabic_PP-OCRv5_rec_mobile.onnx",
            "c1192e632d0baa9146ae5b756a0e635e3dc63c1733737ebfd1629e87144e9295",
        ),
        "devanagari": (
            "devanagari_PP-OCRv5_rec_mobile.onnx",
            "d6f0a906580e3fa6b324a318718f1f31f268b6ea8ef985f91c2012a37f52c91e",
        ),
        "tamil": (
            "ta_PP-OCRv5_rec_mobile.onnx",
            "a42448808b7dea87597336f12438935f40353f1949e8360acd9e06b4da21bfe1",
        ),
        "thai": (
            "th_PP-OCRv5_rec_mobile.onnx",
            "de541dd83161c241ff426f7ecfd602a0ba77d686cf3ab9a6c255ea82fd08006e",
        ),
        "han": (
            "ch_PP-OCRv5_rec_mobile.onnx",
            "5825fc7ebf84ae7a412be049820b4d86d77620f204a041697b0494669b1742c5",
        ),
        "kana": (
            "ch_PP-OCRv5_rec_mobile.onnx",
            "5825fc7ebf84ae7a412be049820b4d86d77620f204a041697b0494669b1742c5",
        ),
        "hangul": (
            "korean_PP-OCRv5_rec_mobile.onnx",
            "cd6e2ea50f6943ca7271eb8c56a877a5a90720b7047fe9c41a2e541a25773c9b",
        ),
    }
)

AVAILABLE_SCRIPTS: frozenset[ScriptName] = frozenset(SCRIPT_OCR_MODELS.keys())
UNSUPPORTED_LATIN_LANGUAGES: frozenset[LanguageCode] = frozenset({"ro", "vi", "yo", "ha", "uz"})


def rapidocr_root(models_dir: Path) -> Path:
    return models_dir / "rapidocr"


def det_model_path(models_dir: Path) -> Path:
    return rapidocr_root(models_dir) / "det" / DET_MODEL_NAME


def rec_model_path(models_dir: Path, script: ScriptName) -> Path | None:
    spec = SCRIPT_OCR_MODELS.get(script)
    if spec is None:
        return None
    return rapidocr_root(models_dir) / script / spec[0]


def rec_model_url(script: ScriptName) -> str | None:
    spec = SCRIPT_OCR_MODELS.get(script)
    if spec is None:
        return None
    return f"{BASE_REC_URL}{spec[0]}"


def rec_model_sha256(script: ScriptName) -> str | None:
    spec = SCRIPT_OCR_MODELS.get(script)
    return spec[1] if spec is not None else None


def resolve_script_for_language(language_hint: LanguageCode) -> tuple[ScriptName, bool]:
    script = LANGUAGE_SCRIPT[language_hint]
    if script not in AVAILABLE_SCRIPTS:
        return (script, False)
    if script == "latin" and language_hint in UNSUPPORTED_LATIN_LANGUAGES:
        return (script, False)
    return (script, True)
