"""Language Detection, Identity System Prompting & Output Compliance Controller (Phase 19.10).

Guarantees:
1. Default behavior: Vietnamese input -> Vietnamese output; English input -> English output;
   ambiguous short queries default to Vietnamese (`vi`).
2. Explicit override: Honors user-requested output language (English, Vietnamese, or Chinese
   only when explicitly requested).
3. Post-generation enforcement: Validates natural-language prose (excluding code blocks,
   JSON keys, URLs, lot/barcode IDs) so unrequested Chinese characters or wrong-language answers
   are caught, retried with explicit correction, or fail-closed sanitized cleanly.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Awaitable, Callable, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger(__name__)

TERRA_AI_BASE_SYSTEM_PROMPT = (
    "You are Terra AI, a local-first autonomous AI assistant. "
    "Respond in the user's language. Default to Vietnamese. "
    "Never output Chinese unless explicitly requested. "
    "Provide accurate, structured and evidence-grounded answers. "
    "Do not translate code blocks, identifiers, lot codes, barcodes, CAS numbers, URLs, or technical symbols."
)

# Distinctive Vietnamese characters & common unaccented keywords
_VI_DIACRITIC_RE = re.compile(
    r"[ăâđêôơưĂÂĐÊÔƠƯàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ"
    r"ÀÁẢÃẠẰẮẲẴẶẦẤẨẪẬÈÉẺẼẸỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌỒỐỔỖỘỜỚỞỠỢÙÚỦŨỤỪỨỬỮỰỲÝỶỸỴ]"
)
_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_LATIN_WORD_RE = re.compile(r"\b[a-zA-Z]{2,}\b")

_CODE_FENCE_RE = re.compile(r"```[\s\S]*?```", re.MULTILINE)
_INLINE_CODE_RE = re.compile(r"`[^`]+`")
_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_ID_TOKEN_RE = re.compile(r"\b(?:LOT|EVID|CAS|GTIN|EAN|HQ|QCVN|ISO)-[A-Za-z0-9_-]+\b", re.IGNORECASE)

_VI_COMMON_WORDS = {
    "và", "của", "là", "có", "không", "trong", "cho", "với", "được", "này", "đó",
    "những", "các", "về", "khi", "để", "một", "nhiều", "người", "an", "toàn", "lô",
    "hàng", "sản", "phẩm", "thu", "hồi", "kiểm", "tra", "bằng", "chứng", "kết", "quả",
    "tiếng", "việt", "vui", "lòng", "trả", "lời", "dữ", "liệu", "sữa", "thuốc",
    # Common unaccented Vietnamese markers & slang
    "kiem", "tra", "lo", "hang", "san", "pham", "ma", "vach", "thu", "hoi", "an", "toan",
    "tieng", "viet", "khong", "duoc", "cua", "va", "bang", "chung", "sua", "dom", "thuu", "hoii",
}

_EN_COMMON_WORDS = {
    "the", "is", "are", "was", "were", "and", "or", "with", "for", "from", "this",
    "that", "please", "check", "verify", "safety", "product", "batch", "recall",
    "evidence", "result", "results", "report", "summary", "explain", "what", "why",
    "how", "english", "respond", "answer", "analysis", "system", "local", "model",
    "based", "data", "status", "valid", "found", "insufficient", "not", "no",
    "hello", "can", "you", "help", "write", "give", "list", "show", "need", "want",
    "about", "water", "air", "chemical", "risk", "dose", "test", "tell", "me",
}

_EXPLICIT_EN_RE = re.compile(
    r"(?:"
    r"\b(?:respond|reply|answer|write|output|explain|translate)\s+(?:strictly\s+)?in\s+english\b"
    r"|\benglish\s+only\b"
    r"|(?:trả\s+lời|viết|giải\s+thích|phản\s+hồi|dịch|nói)\s+(?:bằng|sang)\s+tiếng\s+anh\b"
    r"|\bbằng\s+tiếng\s+anh\b"
    r")",
    re.IGNORECASE,
)
_EXPLICIT_VI_RE = re.compile(
    r"(?:"
    r"\b(?:respond|reply|answer|write|output|explain|translate)\s+(?:strictly\s+)?in\s+vietnamese\b"
    r"|\bvietnamese\s+only\b"
    r"|(?:trả\s+lời|viết|giải\s+thích|phản\s+hồi|dịch|nói)\s+(?:bằng|sang)\s+tiếng\s+việt\b"
    r"|\bbằng\s+tiếng\s+việt\b"
    r")",
    re.IGNORECASE,
)
_EXPLICIT_ZH_RE = re.compile(
    r"(?:"
    r"\b(?:respond|reply|answer|write|output|explain|translate)\s+(?:strictly\s+)?in\s+chinese\b"
    r"|\bmandarin\b"
    r"|(?:trả\s+lời|viết|giải\s+thích|phản\s+hồi|dịch|nói)\s+(?:bằng|sang)\s+tiếng\s+(?:trung|hoa)\b"
    r"|\bbằng\s+tiếng\s+(?:trung|hoa)\b"
    r")",
    re.IGNORECASE,
)


class LanguageDecision(BaseModel):
    """Resolved input and target response language decision."""

    model_config = ConfigDict(extra="forbid")

    detected_input_language: Literal["vi", "en", "zh", "unknown"]
    target_language: Literal["vi", "en", "zh"]
    explicit_override: bool = False
    allow_chinese: bool = False
    reason: str


class LanguageValidationResult(BaseModel):
    """Validation verdict evaluating whether generated text satisfies language constraints."""

    model_config = ConfigDict(extra="forbid")

    is_valid: bool
    target_language: Literal["vi", "en", "zh"]
    detected_output_language: Literal["vi", "en", "zh", "unknown"]
    contains_forbidden_chinese: bool = False
    chinese_char_count: int = 0
    reason: str = ""


class LanguageEnforcementResult(BaseModel):
    """Outcome of post-generation language validation and optional correction retries."""

    model_config = ConfigDict(extra="forbid")

    text: str
    target_language: Literal["vi", "en", "zh"]
    validation: LanguageValidationResult
    retries_used: int = 0
    correction_applied: bool = False
    fallback_applied: bool = False


class LanguageController:
    """Deterministic language detector, prompt builder, and post-generation validator."""

    def __init__(self, default_language: Literal["vi", "en"] = "vi"):
        self.default_language: Literal["vi", "en"] = default_language if default_language in ("vi", "en") else "vi"

    @staticmethod
    def _strip_technical_spans(text: str) -> str:
        """Remove fenced code, inline code, URLs, and domain IDs before prose language analysis."""
        cleaned = _CODE_FENCE_RE.sub(" ", text or "")
        cleaned = _INLINE_CODE_RE.sub(" ", cleaned)
        cleaned = _URL_RE.sub(" ", cleaned)
        cleaned = _ID_TOKEN_RE.sub(" ", cleaned)
        return cleaned.strip()

    def detect_language(self, text: str) -> Literal["vi", "en", "zh", "unknown"]:
        """Classify natural-language text selecting dominant language across mixed VI/EN inputs."""
        prose = self._strip_technical_spans(text)
        if not prose:
            return "unknown"

        cjk_count = len(_CJK_RE.findall(prose))
        words_raw = prose.split()
        words = [w.lower() for w in _LATIN_WORD_RE.findall(prose)]

        if cjk_count >= 2 and cjk_count > len(words):
            return "zh"

        vi_hits = sum(1 for w in words if w in _VI_COMMON_WORDS)
        en_hits = sum(1 for w in words if w in _EN_COMMON_WORDS)
        vi_diacritic_words = sum(1 for tok in words_raw if _VI_DIACRITIC_RE.search(tok))

        vi_score = vi_diacritic_words * 2.0 + vi_hits
        en_score = en_hits * 1.5

        if vi_score == 0 and en_score == 0:
            return "unknown"
        if en_score > vi_score and en_hits >= 2:
            return "en"
        if vi_score >= en_score and (vi_diacritic_words >= 1 or vi_hits >= 1):
            return "vi"
        if en_hits >= 1:
            return "en"
        return "unknown"

    def resolve_target_language(
        self,
        user_query: str,
        explicit_preference: Optional[str] = None,
    ) -> LanguageDecision:
        """Determine authoritative target response language from query, override phrase, or default."""
        pref = (explicit_preference or "").strip().lower()
        if pref in ("en", "english"):
            return LanguageDecision(
                detected_input_language=self.detect_language(user_query),
                target_language="en",
                explicit_override=True,
                allow_chinese=False,
                reason="Explicit preference parameter set to English.",
            )
        if pref in ("vi", "vietnamese"):
            return LanguageDecision(
                detected_input_language=self.detect_language(user_query),
                target_language="vi",
                explicit_override=True,
                allow_chinese=False,
                reason="Explicit preference parameter set to Vietnamese.",
            )
        if pref in ("zh", "chinese"):
            return LanguageDecision(
                detected_input_language=self.detect_language(user_query),
                target_language="zh",
                explicit_override=True,
                allow_chinese=True,
                reason="Explicit preference parameter set to Chinese.",
            )

        detected_in = self.detect_language(user_query)

        if _EXPLICIT_ZH_RE.search(user_query or ""):
            return LanguageDecision(
                detected_input_language=detected_in,
                target_language="zh",
                explicit_override=True,
                allow_chinese=True,
                reason="User explicitly requested Chinese response.",
            )
        if _EXPLICIT_EN_RE.search(user_query or ""):
            return LanguageDecision(
                detected_input_language=detected_in,
                target_language="en",
                explicit_override=True,
                allow_chinese=False,
                reason="User explicitly requested English response.",
            )
        if _EXPLICIT_VI_RE.search(user_query or ""):
            return LanguageDecision(
                detected_input_language=detected_in,
                target_language="vi",
                explicit_override=True,
                allow_chinese=False,
                reason="User explicitly requested Vietnamese response.",
            )

        if detected_in == "en":
            return LanguageDecision(
                detected_input_language="en",
                target_language="en",
                explicit_override=False,
                allow_chinese=False,
                reason="English input detected.",
            )
        if detected_in == "zh":
            # Chinese input without explicit Chinese output request falls back to default Vietnamese/English safety rule
            return LanguageDecision(
                detected_input_language="zh",
                target_language=self.default_language,
                explicit_override=False,
                allow_chinese=False,
                reason="CJK input without explicit Chinese output request -> defaulting to non-Chinese target.",
            )
        return LanguageDecision(
            detected_input_language=detected_in,
            target_language=self.default_language if detected_in == "unknown" else detected_in,
            explicit_override=False,
            allow_chinese=False,
            reason=f"Defaulting to '{self.default_language}' (detected={detected_in}).",
        )

    def build_system_prompt(
        self,
        decision: LanguageDecision,
        extra_instructions: Optional[str] = None,
    ) -> str:
        """Build Terra AI's identity and strict language compliance system prompt."""
        lang_labels = {
            "vi": "Vietnamese (Tiếng Việt)",
            "en": "English",
            "zh": "Chinese (explicitly requested by user)",
        }
        parts = [
            TERRA_AI_BASE_SYSTEM_PROMPT,
            f"MANDATORY OUTPUT LANGUAGE: Write all natural-language explanations strictly in {lang_labels[decision.target_language]}.",
        ]
        if not decision.allow_chinese:
            parts.append("STRICT PROHIBITION: Do NOT output Chinese characters (汉字/漢字) anywhere in your answer.")
        if extra_instructions and extra_instructions.strip():
            parts.append(extra_instructions.strip())
        return "\n".join(parts)

    def build_correction_prompt(self, decision: LanguageDecision, bad_output: str, reason: str) -> str:
        """Build an explicit rewrite instruction when output fails post-generation validation."""
        target_name = {"vi": "Vietnamese", "en": "English", "zh": "Chinese"}[decision.target_language]
        return (
            f"LANGUAGE COMPLIANCE CORRECTION REQUIRED ({reason}).\n"
            f"Rewrite the following draft answer strictly in {target_name}.\n"
            "Rules:\n"
            "- Keep all factual meaning, code blocks, JSON keys, URLs, lot codes, barcodes, and technical identifiers EXACTLY intact.\n"
            + ("- Remove all Chinese characters completely.\n" if not decision.allow_chinese else "")
            + "\nDraft to rewrite:\n"
            + bad_output
        )

    def validate_output(
        self,
        text: str,
        target_language: Literal["vi", "en", "zh"],
        allow_chinese: bool = False,
    ) -> LanguageValidationResult:
        """Validate generated response prose against target language and Chinese-suppression rules."""
        prose = self._strip_technical_spans(text)
        cjk_matches = _CJK_RE.findall(prose)
        cjk_count = len(cjk_matches)

        if cjk_count > 0 and not allow_chinese:
            return LanguageValidationResult(
                is_valid=False,
                target_language=target_language,
                detected_output_language="zh",
                contains_forbidden_chinese=True,
                chinese_char_count=cjk_count,
                reason=f"Forbidden Chinese/CJK characters detected ({cjk_count} chars) without explicit request.",
            )

        detected_out = self.detect_language(prose)
        words = [w.lower() for w in _LATIN_WORD_RE.findall(prose)]
        vi_diacritics = len(_VI_DIACRITIC_RE.findall(prose))

        # Ignore very short JSON/status strings without sufficient prose to judge mismatch safely
        if len(words) < 4 and cjk_count == 0:
            return LanguageValidationResult(
                is_valid=True,
                target_language=target_language,
                detected_output_language=detected_out if detected_out != "unknown" else target_language,
                reason="Short technical or JSON payload accepted.",
            )

        if target_language == "vi":
            # Reject clearly English-dominant multi-word prose when Vietnamese was required
            en_hits = sum(1 for w in words if w in _EN_COMMON_WORDS)
            vi_hits = sum(1 for w in words if w in _VI_COMMON_WORDS)
            if vi_diacritics == 0 and vi_hits == 0 and len(words) >= 6 and en_hits >= 2:
                return LanguageValidationResult(
                    is_valid=False,
                    target_language=target_language,
                    detected_output_language="en",
                    reason="Expected Vietnamese response, but output prose is English.",
                )

        elif target_language == "en":
            # Reject response containing strong Vietnamese prose when English was required
            if vi_diacritics >= 4:
                vi_hits = sum(1 for w in words if w in _VI_COMMON_WORDS)
                en_hits = sum(1 for w in words if w in _EN_COMMON_WORDS)
                if vi_hits > en_hits or vi_diacritics >= max(6, len(words)):
                    return LanguageValidationResult(
                        is_valid=False,
                        target_language=target_language,
                        detected_output_language="vi",
                        reason="Expected English response, but output prose is primarily Vietnamese.",
                    )

        elif target_language == "zh" and allow_chinese and cjk_count == 0:
            return LanguageValidationResult(
                is_valid=False,
                target_language=target_language,
                detected_output_language=detected_out,
                reason="Expected Chinese response per explicit user request, but output lacks Chinese characters.",
            )

        return LanguageValidationResult(
            is_valid=True,
            target_language=target_language,
            detected_output_language=detected_out if detected_out != "unknown" else target_language,
            chinese_char_count=cjk_count,
            reason="Output satisfies language compliance policy.",
        )

    @staticmethod
    def _safe_localized_fallback(target_language: Literal["vi", "en", "zh"], reason: str) -> str:
        if target_language == "en":
            return (
                "Terra AI suppressed a non-compliant model response that violated output language constraints "
                f"({reason}). Please retry or verify the underlying grounded evidence directly."
            )
        return (
            "Terra AI đã chặn phản hồi không tuân thủ quy tắc ngôn ngữ đầu ra "
            f"({reason}). Vui lòng thử lại hoặc đối chiếu trực tiếp bằng chứng đã xác thực."
        )

    def enforce_language(
        self,
        initial_text: str,
        decision: LanguageDecision,
        rewrite_fn: Optional[Callable[[str], str]] = None,
        max_retries: int = 2,
    ) -> LanguageEnforcementResult:
        """Validate `initial_text` and perform bounded rewrite retries if language rules are violated."""
        current = initial_text
        val = self.validate_output(current, decision.target_language, allow_chinese=decision.allow_chinese)
        if val.is_valid:
            return LanguageEnforcementResult(
                text=current,
                target_language=decision.target_language,
                validation=val,
            )

        retries = 0
        if rewrite_fn is not None:
            for attempt in range(max_retries):
                retries = attempt + 1
                correction_prompt = self.build_correction_prompt(decision, current, val.reason)
                try:
                    current = rewrite_fn(correction_prompt)
                except Exception as exc:
                    logger.warning("Language correction rewrite attempt %d failed: %s", retries, exc)
                    break
                val = self.validate_output(current, decision.target_language, allow_chinese=decision.allow_chinese)
                if val.is_valid:
                    return LanguageEnforcementResult(
                        text=current,
                        target_language=decision.target_language,
                        validation=val,
                        retries_used=retries,
                        correction_applied=True,
                    )

        # Fail closed cleanly if forbidden Chinese remains unfixable after retries
        if val.contains_forbidden_chinese and not decision.allow_chinese:
            safe_msg = self._safe_localized_fallback(decision.target_language, val.reason)
            return LanguageEnforcementResult(
                text=safe_msg,
                target_language=decision.target_language,
                validation=val,
                retries_used=retries,
                correction_applied=retries > 0,
                fallback_applied=True,
            )

        return LanguageEnforcementResult(
            text=current,
            target_language=decision.target_language,
            validation=val,
            retries_used=retries,
            correction_applied=retries > 0,
            fallback_applied=False,
        )

    async def aenforce_language(
        self,
        initial_text: str,
        decision: LanguageDecision,
        arewrite_fn: Optional[Callable[[str], Awaitable[str]]] = None,
        max_retries: int = 2,
    ) -> LanguageEnforcementResult:
        """Async version of `enforce_language` supporting async correction callbacks."""
        current = initial_text
        val = self.validate_output(current, decision.target_language, allow_chinese=decision.allow_chinese)
        if val.is_valid:
            return LanguageEnforcementResult(
                text=current,
                target_language=decision.target_language,
                validation=val,
            )

        retries = 0
        if arewrite_fn is not None:
            for attempt in range(max_retries):
                retries = attempt + 1
                correction_prompt = self.build_correction_prompt(decision, current, val.reason)
                try:
                    current = await arewrite_fn(correction_prompt)
                except Exception as exc:
                    logger.warning("Async language correction attempt %d failed: %s", retries, exc)
                    break
                val = self.validate_output(current, decision.target_language, allow_chinese=decision.allow_chinese)
                if val.is_valid:
                    return LanguageEnforcementResult(
                        text=current,
                        target_language=decision.target_language,
                        validation=val,
                        retries_used=retries,
                        correction_applied=True,
                    )

        if val.contains_forbidden_chinese and not decision.allow_chinese:
            safe_msg = self._safe_localized_fallback(decision.target_language, val.reason)
            return LanguageEnforcementResult(
                text=safe_msg,
                target_language=decision.target_language,
                validation=val,
                retries_used=retries,
                correction_applied=retries > 0,
                fallback_applied=True,
            )

        return LanguageEnforcementResult(
            text=current,
            target_language=decision.target_language,
            validation=val,
            retries_used=retries,
            correction_applied=retries > 0,
            fallback_applied=False,
        )
