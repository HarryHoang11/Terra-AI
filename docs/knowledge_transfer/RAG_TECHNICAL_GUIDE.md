# HƯỚNG DẪN KỸ THUẬT RAG — HỆ THỐNG TRUY XUẤT TRI THỨC & CHỨNG CỨ TERRA AI

Tài liệu này mô tả chi tiết đường đi dữ liệu qua **toàn bộ chu trình RAG (Retrieval-Augmented Generation)** và **Vision/OCR Ingestion** trong Terra AI, từ lúc tiếp nhận tài liệu/hình ảnh thô cho đến lúc tạo câu trả lời kèm trích dẫn (`GroundedCitation`) bất biến.

---

## 1. Bức tranh toàn cảnh Pipeline RAG của Terra AI

Khác với RAG truyền thống chỉ cắt đoạn văn bản (`chunking`) rồi tìm cosine similarity, Terra AI thiết kế **Adaptive Evidence-Centric RAG**:
- **Đơn vị tri thức chuẩn là `EvidenceRecord` / `UnifiedEvidenceRecord`** (không phải đoạn văn tự do), có bắt buộc: `evidence_id`, `source_id`, `publisher`, `fetched_at`, `raw_artifact_hash` (SHA-256), `review_status`, `tenant_id`, tùy chọn `lot_or_barcode`, `geo_point`, và `vector_embedding` (`1536` chiều).
- **Ưu tiên khớp chính xác mã định danh trước tìm kiếm ngữ nghĩa**: Trong bài toán truy xuất nguồn gốc, một lô `LOT-2026-A` chỉ khác `LOT-2026-B` đúng 1 ký tự — tìm vector mờ thông thường rất dễ nhầm hai lô với nhau! Do đó Terra AI dùng kiến trúc **Fast-Path Exact B-Tree + BM25 + pgvector HNSW + Reciprocal Rank Fusion (RRF)**.

```mermaid
flowchart LR
    Ingest["1. Image / Raw Doc Ingestion<br/>services/vision/ingestion.py"] --> OCR["2. Safe OCR & Text Extraction<br/>Tesseract (vie+eng) + NFC + Ambiguity Flags"]
    OCR --> Schema["3. Schema Normalization & Chunk/Field Extraction<br/>EvidenceRecord (extracted_fields + SHA-256)"]
    Schema --> Embed["4. Embedding Generation<br/>BaseEmbeddingProvider (1536-dim)"]
    Embed --> Store[("5. PostgreSQL + pgvector<br/>B-Tree + HNSW Cosine Index")]

    Query["User Query"] --> QN["QueryNormalizer<br/>(Lot, GTIN, CAS, Negation, Ambiguity)"]
    QN --> Sel{"AdaptiveRetrievalSelector"}
    Sel -->|"Clarify / Negative"| Abstain["Fail-Fast / Principled Abstention<br/>(0 DB hits)"]
    Sel -->|"Exact ID (Lot/GTIN/CAS/Station)"| BTree["Fast-Path Lookup<br/>(find_by_lot_or_barcode / entity_id)"]
    Sel -->|"Natural Language / Cross-Domain"| Hybrid["Hybrid Pipeline<br/>BM25Scorer + pgvector <=> + RRF (k=60)"]
    BTree & Hybrid --> Filter["Tenant Filter + AccessGuard + Conflict Detector"]
    Filter --> Gen["Synthesizer / DeepSeekReasoningEngine"]
    Gen --> Cite["PolicyGate + EvidenceVerifier<br/>(GroundedCitation & ReviewStatus Check)"]
```

---

## 2. Phân tích từng bước trong RAG Pipeline

### Bước 1: Document & Image Ingestion (`services/vision/ingestion.py`)
- Lớp `PackagingLabelIngestionService` kiểm tra an toàn chặt chẽ trước khi lưu hoặc đưa vào OCR:
  - **Chống Path Traversal:** Từ chối tên file chứa `..`, `/`, `\`, ổ đĩa (`:`).
  - **Kiểm tra Magic Bytes & Định dạng:** Đối chiếu header byte thực tế với đuôi file (`.png`, `.jpg`, `.jpeg`, `.webp`, `.bmp`, `.tiff`).
  - **Chống Decompression Bomb:** Giới hạn dung lượng tối đa **20 MB**, kích thước ảnh tối thiểu `200×200 px`, tối đa `8192×8192 px`, khóa `Image.MAX_IMAGE_PIXELS = 64_000_000` (64 Megapixels).
  - **Khử trùng lặp:** Tính `SHA-256` byte ảnh để chặn nạp lặp mẫu trong `_hash_registry`.
  - **Chặn rò rỉ PII khi ingest:** Từ chối hoặc gắn cờ vi phạm nếu metadata chứa PII nhạy cảm.

### Bước 2: Text Extraction & Chunking (`services/vision/extraction.py`, `document_intelligence.py`)
- **OCR thực tế (`TesseractOCREngine`):** Gọi binary Tesseract hệ thống (`tesseract.exe` bản `5.4.0.20240606` trên Windows kèm gói ngôn ngữ `vie`, `eng`, `osd`). Hỗ trợ fallback sang `MockOCREngine` trong unit test offline.
- **Trích xuất trường có cấu trúc (`VisionExtractionService`):**
  - Chuẩn hóa chuỗi tiếng Việt theo **Unicode NFC** (`unicodedata.normalize("NFC", raw_text)`).
  - Bóc tách có cấu trúc từng dòng cho `lot_or_barcode` (`LOT:`, `BATCH:`, `LÔ SX:`, `SỐ LÔ:`), `barcode` (`BARCODE:`, `MÃ VẠCH:`, `EAN:`, `UPC:`), `expiration_date` (`EXP:`, `HSD:`, `HẠN SỬ DỤNG:`), kèm vị trí ký tự `EvidenceSpan(start, end)`.
  - **Quy tắc chống sửa ngầm ký tự nhập nhằng:** Nếu số lô chứa chữ `O` hoặc `I` lẫn với chữ số, hoặc `barcode` không thuần số, hoặc năm chỉ có 2 chữ số, hệ thống giữ nguyên `raw_value`, đặt `normalized_value = None`, gắn cảnh báo vào `ambiguities` và bật `needs_human_review = True`.
- **Về chiến lược Chunking:**
  - *Sự thật trong source code:* Terra AI **không sử dụng Naive Fixed-Size Text Splitter** (như cắt 500 token kèm overlap). Thay vào đó, dữ liệu được lưu dưới dạng **Structured Record Chunking**: mỗi thông báo thu hồi, kết quả quan trắc hay hồ sơ chất hóa học là một `EvidenceRecord` với đoạn văn cốt lõi đặt trong `extracted_fields["excerpt"]` cùng metadata chuẩn hóa (`product_name`, `cas_number`, `station_id`, `status`), còn khi nhúng vector tại `SemanticRetrievalService.index_evidence()` ([semantic_retrieval.py#L61](file:///D:/Terra_ai/services/retrieval/semantic_retrieval.py#L61)), hệ thống ghép `"{publisher} {lot_or_barcode} {extracted_fields key:val}"` (hoặc truyền `text_to_embed` tùy chỉnh).
  - *Bối cảnh dài:* Nếu bảng tài liệu nhiều trang cần phân tích, `DocumentIntelligenceEngine` ([document_intelligence.py](file:///D:/Terra_ai/services/vision/document_intelligence.py)) bóc tách cấu trúc theo `DocumentPage` và `ExtractedTable`.

### Bước 3: Embedding Generation (`packages/providers/embedding.py`)
- **Ràng buộc kích thước:** Khóa cứng ở mức schema và DB là **`DEFAULT_EMBEDDING_DIMENSION = 1536`** (`vector(1536)` trong PostgreSQL), `MAX_BATCH_SIZE = 128`, `MAX_TEXT_LENGTH = 16384`.
- **Các adapter hiện có:**
  - `MockEmbeddingProvider`: Tạo vector đơn vị xác định từ hàm băm văn bản (nhất quán cho lặp test nhưng **không mang ý nghĩa ngữ nghĩa** — từ đồng nghĩa sẽ có cosine similarity thấp).
  - `OpenAICompatibleEmbeddingProvider` & `GeminiEmbeddingProvider`: Gọi REST `/embeddings` hoặc Google Generative AI embedding API.
  - `DeterministicFallbackEmbeddingProvider`: Fallback an toàn khi offline.
- **Hạn chế hiện tại:** `get_embedding_provider()` mặc định trả về `"mock"` nếu không set `TERRA_EMBEDDING_PROVIDER`; chưa tích hợp trực tiếp mô hình embedding cục bộ miễn phí chạy qua Ollama `/api/embeddings` đồng bộ 1536d.

### Bước 4: Vector Search & Hybrid Search (`repository_contract.py`, `hybrid_retrieval.py`)
1. **Dense Vector Search (PostgreSQL + pgvector 0.8.6):**
   - Trong `PostgresEvidenceRepository.search_by_vector()` ([repository_contract.py#L1200](file:///D:/Terra_ai/services/retrieval/repository_contract.py#L1200)), truy vấn dùng toán tử khoảng cách cosine **`(vector_embedding <=> %s::vector) AS cosine_dist`** tận dụng chỉ mục **`idx_evidence_vector_hnsw`** (`USING hnsw (vector_embedding vector_cosine_ops)`).
   - Bắt buộc lọc `tenant_id` (`tenant_id = %s OR tenant_id = 'public' OR tenant_id IS NULL`) ngay trong mệnh đề `WHERE` (hoặc chế độ công khai/default nếu `tenant_id=None`), trả về `cosine_similarity = 1.0 - cosine_distance`.
2. **Sparse Lexical Search (`BM25Scorer` tại [hybrid_retrieval.py#L124](file:///D:/Terra_ai/services/retrieval/hybrid_retrieval.py#L124)):**
   - Cài đặt Okapi BM25 thuần Python ($k_1 = 1.5, b = 0.75$), đánh chỉ mục trên tổ hợp `publisher + lot_or_barcode + entity_id + title + product_name + cas_number + station_id + excerpt`.
3. **Hybrid Fusion (`reciprocal_rank_fusion` tại [hybrid_retrieval.py#L189](file:///D:/Terra_ai/services/retrieval/hybrid_retrieval.py#L189)):**
   - Hòa trộn thứ hạng từ danh sách Vector và danh sách BM25 bằng RRF ($k = 60$).

### Bước 5: Adaptive Retrieval & Routing (`services/retrieval/adaptive_selector.py`)
`AdaptiveRetrievalSelector.select_strategy(query)` gọi `QueryNormalizer.normalize(query)` để phân loại câu hỏi vào **1 trong 5 chiến lược** trước khi chạm tới DB/Vector:

| Chiến lược (`RetrievalStrategy`) | Điều kiện kích hoạt | Cách thực thi | Lý do tồn tại |
|---|---|---|---|
| `CLARIFICATION_REQUIRED` | Câu hỏi quá ngắn/mơ hồ (`norm.is_ambiguous=True`), nhiều lô xung đột trong 1 query | Trả về `[]` ngay lập tức (0 DB calls) | Tránh lãng phí truy vấn & ép hỏi lại đúng lô hàng |
| `PRINCIPLED_ABSTENTION` | Định danh cụ thể (như một số lô chưa tồn tại) tìm không ra trong DB | Trả `[]` và trạng thái `abstained` | **Chặn tuyệt đối RAG tự "bổ sung" lô khác na ná vào ngữ cảnh** |
| `EXACT_IDENTIFIER` | Phát hiện `norm.lot`, `norm.barcode` (đã pass GTIN check), `norm.substance_id` (CAS), hoặc `norm.station_id` | Gọi thẳng `find_by_lot_or_barcode` / `find_by_entity_id` (B-Tree ~0.7–2ms) | Độ chính xác 100% cho mã định danh, không bị nhiễu vector |
| `DOMAIN_AWARE` | Phát hiện `>= 2` lĩnh vực hoặc từ khóa *"liên ngành"*, *"khu công nghiệp"* | Fan-out qua các domain adapter (`Product`, `Health`, `Environment`, `Substance`) | Phục vụ suy luận nối chuỗi Môi trường → Chất → Thực phẩm |
| `HYBRID_SEMANTIC` | Truy vấn ngôn ngữ tự nhiên thuần khái niệm / quy chuẩn | Kết hợp BM25 + Vector Search + RRF | Khai thác cả trùng khớp từ khóa lẫn ngữ nghĩa |

### Bước 6: Reranking & Kiểm tra xung đột nguồn (`CrossSourceContradictionDetector`)
- Trong code hiện tại **CHƯA có Cross-Encoder Neural Reranker** (như BGE-Reranker hay Cohere Rerank). Việc sắp xếp lại (*fusion/reranking*) thực chất được thực hiện thông qua:
  - Reciprocal Rank Fusion (RRF $k=60$) ở [hybrid_retrieval.py](file:///D:/Terra_ai/services/retrieval/hybrid_retrieval.py), và
  - Trọng số ưu tiên exact identifier tại `AdaptiveRetrievalEngine`.
- Sau khi lấy về tập bản ghi, `CrossSourceContradictionDetector` đối chiếu cùng `lot_or_barcode`/`entity_id` qua nhiều nhà xuất bản để phát hiện hai nguồn chính thức mâu thuẫn (`recalled` vs `cleared`), đẩy cờ xung đột lên bước tổng hợp để hạ trạng thái xuống `CONFLICTING_EVIDENCE`.

### Bước 7: Context Assembly, Answer Generation & Citation Attribution
1. **Cách ly ranh giới tin cậy (Untrusted Wrapping):** Dữ liệu từ web ngoài (`WebSearchFetcherTool`) bị bọc thẻ `<untrusted_tool_data>` và lọc câu lệnh tiêm nhiễm prompt (`sanitize_untrusted_tool_output`). Dữ liệu y tế `HEALTH` chỉ được nạp vào context nếu `CrossDomainAccessGuard` xác nhận khớp `requester_user_id`.
2. **Tổng hợp câu trả lời (`Answer Generation`):**
   - Trong luồng `/api/v1/verify` (`AdaptiveReasoningEngine`): Tạo `GroundedAnswer` gồm `claims[]` (`SynthesizedClaim`), `citations[]` (`GroundedCitation`), `match_status`, và tùy chọn gọi `synthesize_with_local_llm()` (DeepSeek).
   - Trong luồng `/api/v1/reason` (`DeepSeekReasoningEngine.solve()`): Đưa tối đa danh sách bằng chứng thu thập được kèm prompt cấu trúc 5 phần vào `deepseek-r1:8b` (khi `use_llm=True`) hoặc tạo bản nháp rule-based (khi `use_llm=False`).
3. **Kiểm định Trích dẫn & Nguồn gốc (`Citation & Source Attribution`):**
   - Mọi `SynthesizedClaim` đều phải đi qua `CriticAgent` (chặn *phantom `evidence_id`*, quá tự tin trên 1 bằng chứng, bịa số lô ngoài OCR) và `PolicyGateEngine` (chặn `ReviewStatus.REJECTED`/`RAW` giả mạo đã xác minh, kiểm tra **Source Freshness TTL** ví dụ thông báo thu hồi tối đa `365 ngày` tại `policy_gate.py:60` ngay cả khi `valid_to=NULL`, và chặn bất kỳ URL nguồn nào không qua `SecureURLValidator`).

---

## 3. Đánh giá Chất lượng Truy xuất (`Retrieval Quality`: Thực vs Giả lập)

| Hạng mục đo | Tình trạng | Số liệu đo & Ghi chú trung thực |
|---|---|---|
| **Offline Synthetic 100-Query RAG Benchmark** ([rag_benchmark_100.py](file:///D:/Terra_ai/benchmarks/phase17_2_7/rag_benchmark_100.py), [rag_benchmark_100_results.json](file:///D:/Terra_ai/reports/phase17_2_7/rag_benchmark_100_results.json)) | **Executed (In-Memory + Mock Embedding)** | Corpus thực tế sinh ra **`90` records**, `100` truy vấn (40 exact, 30 semantic, 15 cross-domain, 15 negative):<br/>- `vector_only` (`MockEmbedding`): Precision@5=`0.02`, Recall@5=`0.052`, MRR=`0.0648`, NDCG@10=`0.0694` (P50=`21.43 ms`) — **rất thấp vì là vector hash ngẫu nhiên!**<br/>- `bm25_only`: Precision@5=`0.204`, Recall@5=`0.812`, MRR=`0.8033`, NDCG@10=`0.8124` (P50=`0.22 ms`)<br/>- `static_hybrid`: Precision@5=`0.106`, Recall@5=`0.418`, MRR=`0.3501`, NDCG@10=`0.4397` (P50=`22.09 ms`) — bị kéo tụt do `vector_only` mock làm nhiễu RRF!<br/>- `adaptive_selector`: **Precision@5=`0.334`, Recall@5=`0.846`, Recall@10=`0.878`, MRR=`0.8583`, NDCG@10=`0.8633`** (P50=`0.40 ms`, P95=`22.81 ms`, Mean=`5.20 ms`). |
| **PostgreSQL HNSW Vector Query Latency** ([latency_reconciliation_evidence.json](file:///D:/Terra_ai/reports/phase17_2_18/latency_reconciliation_evidence.json)) | **Executed Live PostgreSQL 18.6** | Đo truy vấn `<=>` trên `terra_ai_test` (`100` lượt): Mean=`2.91 ms`, P50=`2.82 ms`, P95=`3.83 ms`, P99=`5.80 ms` (trên tập dữ liệu nhỏ `14` dòng kèm `dummy_vec = [0.01]*1536`). |
| **Official Ground-Truth Retrieval Evaluation** ([scripts/evaluate_retrieval.py](file:///D:/Terra_ai/scripts/evaluate_retrieval.py), [reports/retrieval_evaluation_results.json](file:///D:/Terra_ai/reports/retrieval_evaluation_results.json)) | **BLOCKED (`NO_GROUND_TRUTH`)** | File `benchmarks/retrieval/manifest.json` chưa tồn tại (chỉ mới có file mẫu `annotation_template.json`). |
| **Physical Packaging OCR Dataset Evaluation** ([ocr_harness.py](file:///D:/Terra_ai/services/vision/ocr_harness.py), [reports/packaging_inventory_audit.json](file:///D:/Terra_ai/reports/packaging_inventory_audit.json)) | **BLOCKED (`NO_IMAGES`)** | Đã khai báo `20` mẫu annotation thật (`is_synthetic: false`) trong `tests/fixtures/images/manifest.json`, nhưng `present_images_count = 0`, `missing_images_count = 20`. |

**Tóm tắt cho kỹ sư tiếp quản RAG:** Chiến lược định tuyến `AdaptiveRetrievalSelector` + `BM25Scorer` + khóa exact identifier hoạt động xuất sắc về mặt kiến trúc, nhưng **tìm kiếm ngữ nghĩa (semantic embedding) trên dữ liệu tiếng Việt thực tế vẫn chưa có mô hình embedding thật gắn ở local** và tập ground-truth retrieval/OCR thật đang chờ nạp dữ liệu.
