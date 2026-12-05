# HƯỚNG DẪN KIẾN TRÚC AI & HỌC MÁY — LOCAL DEEPSEEK & ĐÁNH GIÁ MÔ HÌNH

Tài liệu này bao phủ trọn vẹn **Phần IV (AI Architecture, Local AI — Ollama vs vLLM, AI Evaluation)** của Terra AI dựa trên đối chiếu mã nguồn tại [packages/providers/](file:///D:/Terra_ai/packages/providers/), [packages/orchestrator/](file:///D:/Terra_ai/packages/orchestrator/), [packages/agents/](file:///D:/Terra_ai/packages/agents/) và kiểm tra runtime thực tế trên máy Windows.

---

## 1. Giải thích tổng quan cho người mới

Terra AI không phải là một wrapper gọi API chatbot. Hệ thống sử dụng kiến trúc **Compound AI (AI Hợp chất)** gồm 3 tầng tư duy rõ ràng:
1. **Tầng Chuẩn hóa & Lập kế hoạch xác định (Python Rules + QueryNormalizer + TaskDecomposer)**: Trước khi tốn bất kỳ token LLM nào, code Python đã tách mã lô (`LOT-*`), kiểm tra check-digit mã vạch GTIN/EAN, số CAS hóa chất, phát hiện phủ định/mâu thuẫn và chia yêu cầu phức tạp thành đồ thị bước chạy (DAG).
2. **Tầng Mô hình Ngôn ngữ Lớn (`DeepSeek-R1 8B` cục bộ qua Ollama)**: Được dùng để hiểu ngữ nghĩa linh hoạt, lập kế hoạch bổ sung, gọi công cụ có kiểm soát và tổng hợp câu trả lời tự nhiên bằng tiếng Việt hoặc tiếng Anh.
3. **Tầng Hậu kiểm & Phán quyết (`CriticAgent` + `EvidenceVerificationEngine` + `PolicyGateEngine`)**: Luôn là thẩm phán cuối cùng. Dù LLM tự tin đến đâu, nếu không trích xuất được `evidence_id` hợp lệ từ DB hoặc phép tính `Dose/HQ` bị sai, hệ thống vẫn chặn xuất bản (`can_publish=False`).

---

## 2. Kiến trúc AI Tổng quát (`AI Architecture`)

### 2.1. Các mô hình & nhà cung cấp AI được khai báo trong mã nguồn

| Thành phần | Định danh trong code | Mô hình mục tiêu | Vai trò trong hệ thống | Trạng thái thực tế (Code & Runtime) |
|---|---|---|---|---|
| **Local Primary LLM** (`OllamaProvider`) | `packages/providers/ollama.py` (`provider_id="ollama"`) | `deepseek-r1:8b` (`Q4_K_M`, Qwen3 base `8.2B`) | Lập luận chính, tổng hợp báo cáo, gọi tool dạng JSON rút gọn, dịch/diễn giải VI–EN | **VERIFIED LIVE** (Ollama `0.40.21` tại `127.0.0.1:11434`) |
| **Local Custom Alias** | `terra-deepseek` (`OLLAMA_MODEL`) | Custom `Modelfile` của `deepseek-r1:8b` | Tùy chọn alias mang system prompt nội bộ | **DOCUMENTED ONLY** (Chưa cài trong `ollama list` hiện tại) |
| **Cloud Gemini LLM** (`GeminiRESTProvider`) | `packages/providers/llm.py` (`provider_id="gemini"`) | `gemini-2.0-flash`, `gemini-2.0-flash-lite`, `gemini-1.5-pro` | Bộ phân tuyến đa mô hình từ giai đoạn Phase 9E–18 | **BLOCKED** (`GEMINI_API_KEY` không cấu hình; bị khóa bởi `TERRA_LOCAL_ONLY_LLM=True`) |
| **Generic OpenAI / vLLM Adapter** (`OpenAICompatibleProvider`) | `packages/providers/llm.py:908` (`provider_id="openai_compatible"`) | `gpt-4o-mini` (mặc định nếu không override) | Gọi `/v1/chat/completions` tương thích OpenAI, Groq, vLLM, LocalAI | **CODE ONLY** (Không chạy/chưa từng test với server vLLM thực) |
| **Deterministic Fallback LLM** | `packages/providers/llm.py:1077` (`provider_id="fallback"`) | `deterministic-rule-v1` | Trả cấu trúc JSON an toàn đánh dấu `fallback_applied=True` khi LLM offline | **VERIFIED** (Tích hợp luồng hạ cấp) |
| **Mock LLM** (`MockLLMProvider`) | `packages/providers/llm.py:556` | `mock-llm-v1` | Giả lập kịch bản cố định phục vụ kiểm thử đơn vị & benchmark 12 hạng mục | **VERIFIED** (Dùng rộng rãi trong Offline CI) |
| **Embedding Models** | `packages/providers/embedding.py` | Mặc định `MockEmbeddingProvider` (1536d); hỗ trợ cấu trúc Gemini/OpenAI-compat | Tạo vector 1536 chiều cho `pgvector` | **MOCK-DEFAULT** (Xem mục 2.5 về thiếu sót Ollama embedding) |

### 2.2. Cách tích hợp & Tái sử dụng Singleton (`CentralModelManager`)
Trước Phase 19.10, các agent tự khởi tạo `get_llm_provider()` rải rác. Từ Phase 19.10, mọi thành phần đều đi qua **`CentralModelManager.get_provider()`** ([packages/providers/ollama.py#L1425](file:///D:/Terra_ai/packages/providers/ollama.py#L1425)):
- Bảo đảm `apps/staging_app.py` (`/api/v1/verify`, `/api/v1/reason`, `/health/llm`), `AgentOrchestrator.create_default()`, `SupervisorAgent`, `GroundedSynthesizer`, `CompoundAISystem`, `AdaptiveReasoningEngine` và 4 domain agents (`Product`, `Environmental`, `Substance`, `SyntheticClinical`) chia sẻ **duy nhất 1 instance `OllamaProvider`** và **1 `OllamaResourceManager`**.
- Factory gốc `get_llm_provider()` trong [llm.py#L1119](file:///D:/Terra_ai/packages/providers/llm.py#L1119) hiện đổi mặc định sang `"ollama"` (trước Phase 19.10 từng là `"mock"`/`"gemini"`).

### 2.3. Model Routing & Model Fallback
1. **Model Routing (`ModelTaskRouter` tại [llm.py#L211](file:///D:/Terra_ai/packages/providers/llm.py#L211)):**
   - Hỗ trợ ánh xạ 8 loại tác vụ (`ROUTING`, `EXTRACTION`, `SYNTHESIS`, `COMPLEX_REASONING`, `CRITIC`, `CRITICISM`, `VERIFICATION`, `GENERAL`).
   - Khi chạy Gemini cũ, router chia 3 tầng (`gemini-2.0-flash-lite` / `2.0-flash` / `1.5-pro`).
   - Khi chạy local Ollama (`OllamaProvider.__init__` tại [ollama.py#L992](file:///D:/Terra_ai/packages/providers/ollama.py#L992)), `ModelTaskRouter.for_local_ollama(eff_model)` tự động ánh xạ **tất cả 8 tác vụ về cùng `deepseek-r1:8b`** để không bao giờ hoán đổi liên tục hai model làm cạn RAM/VRAM.
2. **Circuit Breaker & Fallback ([llm.py#L260](file:///D:/Terra_ai/packages/providers/llm.py#L260), [ollama.py](file:///D:/Terra_ai/packages/providers/ollama.py)):**
   - Mỗi provider gắn một `CircuitBreaker` (`failure_threshold=3`) mở mạch sau 3 lỗi liên tiếp để tránh treo luồng chờ timeout 240s–500s.
   - `BaseLLMProvider` thực hiện retry có giới hạn + `compute_jittered_backoff` chỉ cho các lỗi tạm thời (`is_transient=True` như `LLMTimeoutError`, `LLMRateLimitError`, HTTP 503) và **không retry** lỗi cấu hình hay lỗi xác thực (`401/403`).
   - Tại `DeepSeekReasoningEngine.solve()`, nếu Ollama sập giữa chừng (`OLLAMA_UNAVAILABLE`/`MODEL_TIMEOUT`), engine **không im lặng chuyển sang API cloud trả phí** (cấm tuyệt đối) mà bảo toàn toàn bộ `EvidenceRecord` đã thu thập từ tool DB và trả `status="partial"`, `verification_state="UNVERIFIED"`, `can_publish=False`.

### 2.4. Quản lý Ngữ cảnh (Context Management), Prompt Management & Xử lý kết quả

- **Quản lý ngữ cảnh & Cắt tỉa ngân sách token (`trim_messages_to_budget` tại [ollama.py#L694](file:///D:/Terra_ai/packages/providers/ollama.py#L694)):**
  - `OllamaResourceManager` đọc RAM khả dụng qua `psutil` (nếu có) và tự hạ trần `num_ctx` từ `4096` xuống `3072` (nếu RAM trống `< 2 * min_free_ram_mb`) hoặc `2048` (nếu `< 1024 MB`), đồng thời ném `LLMResourceExhaustedError` nếu dưới `512 MB`.
  - Lịch sử hội thoại vượt quá ngân sách token sẽ bị cắt bớt theo FIFO trong khi giữ nguyên thông điệp hệ thống và câu hỏi hiện tại.
- **Tối ưu Tool Schema cho DeepSeek (`DeepSeekToolAdapter` tại [reasoning_engine.py#L135](file:///D:/Terra_ai/packages/orchestrator/reasoning_engine.py#L135)):**
  - *Vấn đề thực tế đã gặp ở Phase 19.10:* Gửi full JSON schema kèm nested Pydantic `$defs` qua tham số `tools` gốc của Ollama làm system prompt phình to, khiến model 8B chạy hybrid CPU+GPU chạm ngưỡng timeout `180s`.
  - *Giải pháp đã triển khai:* `_compact_schema()` lược bỏ `$defs`, `additionalProperties`, description rườm rà; mặc định `use_native_tool_api=False` để model phát JSON tool-call envelope gọn nhẹ (nhưng `extract_tool_calls()` vẫn hỗ trợ đọc cả native Ollama `tool_calls` lẫn JSON envelope).
  - *Bảo vệ Injection:* Kết quả trả về từ tool được hàm `sanitize_untrusted_tool_output()` lọc các mẫu tấn công prompt (`ignore previous instructions`, `override security`, ...) và bọc trong thẻ `<untrusted_tool_data source="..." treat_as_data_only="true">`.
- **Prompt Management (`PromptRegistry` tại [packages/prompts/registry.py](file:///D:/Terra_ai/packages/prompts/registry.py)):**
  - Quản lý 4 prompt văn bản có kiểm băm SHA-256: `router.v1.txt`, `ocr_extractor.v1.txt`, `grounded_synthesizer.v1.txt`, `verifier.v1.txt`.
  - *Mâu thuẫn cần lưu ý:* `DeepSeekReasoningEngine` & `TaskDecomposer` dùng system prompts dựng động kèm hướng dẫn ngôn ngữ và schema JSON thay vì gọi trực tiếp cả 4 file prompt v1 này.
- **Xử lý & Kiểm soát kết quả đầu ra (`OllamaResponseParser`, `SafeLLMParser`, `LanguageController`, `OutputQualityController`):**
  1. **Cô lập `<think>`**: `OllamaResponseParser` hỗ trợ stream NDJSON và non-stream, tách rời trường `thinking` gốc của Ollama cũng như các thẻ `<think>...</think>` (kể cả thẻ `<think>` bị cắt nửa chừng do hết `max_tokens`). Phần suy luận không bao giờ xuất hiện trong `final_output_text` (`private_reasoning_exposed=False`).
  2. **Khắc phục đặc thù DeepSeek-R1 + Ollama `0.40.x`**: Quá trình test thực tế Phase 19.11 phát hiện Ollama (`0.40.19`–`0.40.21`) **bỏ qua tham số `think=False`** đối với `deepseek-r1:8b`, nghĩa là model vẫn luôn sinh khối `<think>` ngốn phần lớn ngân sách token (`max_tokens`). Do đó cấu hình mặc định trong [settings.py](file:///D:/Terra_ai/packages/config/settings.py) đã được chỉnh lên `ollama_timeout_seconds = 500.0` và `DeepSeekReasoningEngine` có cơ chế bounded recovery pass nếu CoT ăn hết token mà chưa có câu trả lời cuối.
  3. **Kiểm soát ngôn ngữ VI/EN (`LanguageController`)**: Mặc định bắt buộc trả tiếng Việt khi người dùng hỏi tiếng Việt hoặc trung tính; chuyển sang tiếng Anh khi câu hỏi/chỉ thị yêu cầu tiếng Anh; phát hiện ký tự CJK (`\u4e00–\u9fff` — lỗi cố hữu của dòng model Qwen/DeepSeek) và kích hoạt tối đa `max_language_retries=2` lần viết lại kèm rule-clean cuối cùng.

### 2.5. Khoảng trống kiến trúc AI đáng lưu ý (Source Code Gap)
- **`EmbeddingProvider` chưa đồng bộ với `OllamaProvider` Local-first:** Trong khi LLM đã chuyển mặc định sang `OllamaProvider` gọi `/api/chat`, tệp [packages/providers/embedding.py#L764](file:///D:/Terra_ai/packages/providers/embedding.py#L764) vẫn đặt mặc định `get_embedding_provider()` là `"mock"` (`MockEmbeddingProvider` — băm chuỗi ra vector ngẫu nhiên xác định). Ngoài ra, nhánh `"ollama"` ở dòng 768 chỉ trỏ sang `OpenAICompatibleEmbeddingProvider` (với `DEFAULT_BASE_URL = "https://api.openai.com/v1"` và đòi hỏi đúng 1536 chiều để khớp `vector(1536)` trong PostgreSQL). **Kết luận:** Chưa có local embedding thực sự (như `nomic-embed-text` hoặc `bge-m3` qua `/api/embeddings`) nối vào PostgreSQL 1536 chiều.

---

## 3. Kiểm chứng thực tế AI chạy Local (`Local AI Verification`: Ollama vs vLLM)

Để trả lời trung thực câu hỏi định hướng về **Ollama** và **vLLM**:

| Tiêu chí | Thực tế kiểm chứng trên Source Code | Thực tế kiểm chứng trên Môi trường Host (`D:\Terra_ai`) |
|---|---|---|
| **Ollama + `deepseek-r1:8b`** | **VERIFIED IN CODE:** [ollama.py](file:///D:/Terra_ai/packages/providers/ollama.py) (1.458 dòng) cài đặt đầy đủ sync/async/streaming `/api/chat`, quản lý VRAM/RAM, cache kết quả, ép loopback `http://127.0.0.1:11434`, chặn `:cloud` tags khi `local_only_llm=True`. | **VERIFIED LIVE:** `ollama --version` = `0.40.21`. `ollama list` có `deepseek-r1:8b` (`5.2 GB` GGUF Q4_K_M) và `glm-5.3-flash:cloud` (bị `validate_local_model_name()` chặn!). Hậu tái cấu trúc chạy thực tế `9/9` test Phase 19.10 (`842.22s`) và `2/2` test Phase 19.11 (`257.26s`). |
| **vLLM + `DeepSeek-R1-Distill-Llama-8B`** | **ALIAS ONLY (NO NATIVE vLLM ENGINE):** Trong code chỉ xuất hiện từ khóa `"vllm"` tại docstring và nhánh chuỗi `elif chosen in ("openai", "openai_compatible", "vllm"):` ở [llm.py#L1134](file:///D:/Terra_ai/packages/providers/llm.py#L1134) & [embedding.py#L768](file:///D:/Terra_ai/packages/providers/embedding.py#L768), điều hướng tới client REST `OpenAICompatibleProvider` (yêu cầu tự cấu hình `OPENAI_BASE_URL`). Không có engine, config vLLM hay tham chiếu `DeepSeek-R1-Distill-Llama-8B` nào trong mã vận hành. | **NOT INSTALLED / NOT PRESENT:** Kiểm tra thực tế `pip show vllm` trả `"Package(s) not found: vllm"`; `shutil.which("vllm")` trả `None`. Ngoài ra phần cứng hiện tại là **Windows + Quadro P2000 4 GB VRAM** (vLLM chủ yếu hỗ trợ Linux + cần VRAM lớn hơn 5.2 GB model weights). |

### Thông số phần cứng đo trực tiếp với `deepseek-r1:8b`
Theo [03_hardware_benchmark_4096.json](file:///D:/Terra_ai/reports/phase-19.10/evidence/03_hardware_benchmark_4096.json) và [07_hardware_telemetry.json](file:///D:/Terra_ai/reports/phase-19.11/evidence/07_hardware_telemetry.json):
- **CPU / RAM / GPU:** Intel Core i7-9850H (`6` cores / `12` threads), RAM `32.5 GB` (`31.76 GiB`), NVIDIA Quadro P2000 `4,096 MiB` VRAM.
- **Trước tối ưu (`num_ctx=32768` mặc định của Ollama):** Chiếm `10.0 GB` bộ nhớ tổng (`75% CPU / 25% GPU`), gây áp lực RAM nặng và dễ timeout.
- **Sau tối ưu (`num_ctx=4096`, `max_concurrency=1`):** Giảm xuống **`5.99–6.0 GB`** (`~2.40 GiB` VRAM, chia tải **`43% GPU / 57% CPU`** qua runner `llamacpp`).
- **Tốc độ sinh token thực đo (Live):** **`1.58 tokens/s`** ở benchmark Phase 19.10 (`137.29s` tổng thời gian cho 52 prompt tokens + 211 completion tokens + 603 ký tự thinking bị cô lập); dao động **`~1.20–1.58 tokens/s`** ở các bài stress test Phase 19.11.
- **Chi phí thực tế:** **`$0.00 USD`**.

---

## 4. Đánh giá Chất lượng AI (`AI Evaluation` — Phân biệt Thực vs Mô phỏng)

Trong Terra AI tồn tại **4 tầng đánh giá chất lượng AI** với tính chất hoàn toàn khác nhau — tuyệt đối không được đánh đồng kết quả của bộ mô phỏng với live LLM:

| Bộ đánh giá | Nguồn & Dataset | Phương pháp & Điều kiện chạy | Chỉ số đo chính & Kết quả | Phân loại tính xác thực |
|---|---|---|---|---|
| **1. Phase 19.11 12-Category Eval** ([eval_dataset.json](file:///D:/Terra_ai/benchmarks/phase19_11/eval_dataset.json), [test_phase_19_11_benchmark.py](file:///D:/Terra_ai/tests/test_phase_19_11_benchmark.py)) | `12` kịch bản (`EVAL-01..12`: VI, EN, Math, Code, Science, Logic, Tool RBAC, Planning, Error Recovery, Evidence Abstein, Terra Trace QCVN, OCR) | Chạy với `_EvalMockLLM` (mock transport) để loại bỏ tính bất định của LLM (`03_benchmark_evaluation_results.json`) | **`12/12 PASS`** (`13.95–34.39 ms/ca`), chứng minh logic phân rã DAG, kiểm toán math dose/HQ, RBAC, cảnh báo OCR `0/O` và recovery. | **Deterministic / Mocked LLM** (Thước đo năng lực Orchestration, không phải năng lực trọng số model) |
| **2. Live Ollama Phase 19.10 & 19.11 Integration** ([test_local_deepseek_integration.py](file:///D:/Terra_ai/tests/test_local_deepseek_integration.py), [test_phase_19_11_live_ollama.py](file:///D:/Terra_ai/tests/test_phase_19_11_live_ollama.py)) | `9` bài test Phase 19.10 + `2` bài test Phase 19.11 chạy trực tiếp trên `http://127.0.0.1:11434` (`deepseek-r1:8b`, `num_ctx=4096`) | Gọi model thật có tải vào GPU/RAM, test Vietnamese default, EN switch, JSON schema, CoT `<think>` stripping, tool `rag_retrieval`, cache hit `0 llm_calls`, anti-fabrication `LOT-NONEXISTENT-9999` | Hậu tái cấu trúc: **`9/9 PASS` (`842.22s`)** & **`2/2 PASS` (`257.26s`)** — `0` timeout, `0` leak `<think>`, `0` CJK trong output VI, cache hit tức thời. | **Real End-to-End Local AI Execution** (Số mẫu nhỏ: `11` tests) |
| **3. Reasoning Benchmark Phase 10 (`20` & `30` ca)** ([benchmarks/reasoning/](file:///D:/Terra_ai/benchmarks/reasoning/), [reports/phase10_reasoning_results.json](file:///D:/Terra_ai/reports/phase10_reasoning_results.json)) | Bộ 20 ca baseline và 30 ca nâng cao kiểm tra routing, abstention, lot mismatch | Ghi rõ `"eval_mode": "deterministic_offline"` trong JSON | Baseline 20 ca: **`20/20`**; bộ 30 ca Phase 10: **`27/30 passed, 3 failed`** (trong lịch sử trước khi hoàn thiện Phase 11–12). | **Deterministic Offline Evaluation** |
| **4. Verifier & Exposure Benchmarks** ([reports/phase12e_exposure_benchmark_results.json](file:///D:/Terra_ai/reports/phase12e_exposure_benchmark_results.json), [phase12e2_verifier_confusion_matrix.json](file:///D:/Terra_ai/reports/phase12e2_verifier_confusion_matrix.json)) | `40` kịch bản Exposure Risk & `12` kịch bản ma trận nhầm lẫn Verifier | Chạy engine tính toán khoa học (`ExposureAssessmentEngine`, `IndependentVerifier`) trên kịch bản chuẩn | Exposure: `40` kịch bản; Verifier Confusion Matrix: `TP=4, TN=8, FP=0, FN=0` (`F1=1.0`, `FAR=0.0`, `FRR=0.0`). | **Deterministic Scientific Engine Evaluation** |

> **Cảnh báo trung thực:** Các bài benchmark RAG 100–200 truy vấn và Benchmark 12 hạng mục đều dùng **dữ liệu/transport tổng hợp hoặc giả lập offline** (chi tiết phân tách xem [RAG_TECHNICAL_GUIDE.md](file:///D:/Terra_ai/docs/knowledge_transfer/RAG_TECHNICAL_GUIDE.md) và [PERFORMANCE_BENCHMARK_GUIDE.md](file:///D:/Terra_ai/docs/knowledge_transfer/PERFORMANCE_BENCHMARK_GUIDE.md)). Chưa có một benchmark diện rộng (>= 100 truy vấn thật từ người dùng cuối) chạy end-to-end qua `deepseek-r1:8b` vì thời gian chạy dự kiến với tốc độ `~1.5 tok/s` sẽ mất nhiều giờ đồng hồ.
