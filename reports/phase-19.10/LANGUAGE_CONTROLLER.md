# Language Controller Specification (`packages/orchestrator/language_controller.py`)

**Component:** [language_controller.py](file:///D:/Terra_ai/terra-trace/packages/orchestrator/language_controller.py)

---

## 1. Policy Rules Implemented

| Rule | Behavior |
|---|---|
| **Vietnamese Input** | Responds in Vietnamese (`vi`). |
| **English Input** | Responds in English (`en`). |
| **Explicit Override** | Honors directives such as `"respond in English"`, `"trả lời bằng tiếng Anh"`, `"in Vietnamese"`, or `"bằng tiếng Việt"`. |
| **Ambiguous / ID-only Input** | Queries lacking prose cues (e.g., `"LOT-2026-A1"`, slang/typos like `"thuu hoii sua"`) default cleanly to **Vietnamese (`vi`)**. |
| **Chinese Suppression** | CJK characters (`\u3400-\u4dbf`, `\u4e00-\u9fff`, `\uf900-\ufaff`) outside technical code spans are **forbidden unless explicitly requested** (`"in Chinese"`, `"bằng tiếng Trung"`, `language="zh"`). |
| **Technical Preservation** | Fenced code blocks (` ```...``` `), inline backticks, URLs, and identifiers (`LOT-*`, `EVID-*`, `CAS-*`, `GTIN-*`, `QCVN-*`) are stripped prior to prose analysis so code/IDs are neither false-flagged nor translated. |

---

## 2. Multi-Layer Enforcement (Prompt + Post-Generation Gate)

Prompting alone is never trusted with `deepseek-r1:8b`, because reasoning models trained on multilingual weights can leak Chinese reasoning tokens or switch languages mid-answer:

1. **Input Resolution (`resolve_target_language`):**
   - Inspects explicit API/metadata preference (`explicit_preference`) -> explicit regex override phrases -> deterministic diacritic + lexical word analysis -> `default_language="vi"`.
2. **System Prompt Injection (`build_system_prompt`):**
   - Prepends `TERRA_AI_BASE_SYSTEM_PROMPT` (`"You are Terra AI, a local-first autonomous AI assistant. Respond in the user's language. Default to Vietnamese. Never output Chinese unless explicitly requested. Provide accurate, structured and evidence-grounded answers."`) plus target-language and CJK-prohibition rules.
3. **Post-Generation Output Validation (`validate_output`):**
   - Rejects unrequested CJK characters with `contains_forbidden_chinese=True`.
   - Flags multi-word prose written in the wrong language (English answer for `target="vi"`, or Vietnamese prose for `target="en"`).
   - Accepts concise technical JSON payloads (`< 4` prose words, `0` CJK chars) without breaking schema adherence.
4. **Bounded Correction Retry & Fail-Closed Suppression (`enforce_language` / `aenforce_language`):**
   - Re-prompts up to `max_retries=2` with explicit rewrite instructions preserving code/IDs/JSON keys.
   - If forbidden Chinese persists after retries, suppresses raw model text and returns a clean localized safety fallback (`fallback_applied=True`), guaranteeing unrequested CJK characters never reach callers.

---

## 3. Wired Subsystems

- `DeepSeekReasoningEngine` (`reason()` & `areason()`)
- `CompoundAISystem` (`llm_classify_route()`)
- `AdaptiveReasoningEngine` (`synthesize_with_local_llm()`)
- `SupervisorAgent` & `GroundedSynthesizer` (localized workflow clarification, safety refusal, conflict, and recall summaries while keeping `PolicyGateEngine` mandatory).
