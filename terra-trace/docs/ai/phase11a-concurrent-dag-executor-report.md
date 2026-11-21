# TERRA AI — BÁO CÁO KỸ THUẬT PHASE 11A: TRUE CONCURRENT DAG EXECUTOR

**Dự án:** Terra AI (Hệ thống xác minh an toàn sản phẩm & thu hồi Compound AI)  
**Mã phân đoạn:** Phase 11A — True Concurrent DAG Task Execution Engine  
**Thời gian hoàn thành:** 2026-10-29  
**Môi trường:** Python 3.14.8 on Windows x64, PostgreSQL 18.6 (port 2402) with pgvector v0.8.6  
**Baseline Git:** HEAD `363e99b27102d5a142a8241d2dc8033d59778b60` trên branch `master`  

---

## 1. TỔNG QUAN VÀ MỤC TIÊU PHASE 11A

Trong các phase trước, `TaskExecutionEngine` (`packages/orchestrator/executor.py`) duyệt qua danh sách các bước sẵn sàng (`ready_steps`) bằng vòng lặp tuần tự (`for step in ready_steps:`). Mặc dù `TaskPlanner` đã phân tách DAG thành các tầng độc lập (`allow_parallel=True`), tầng thực thi chưa tận dụng được tính song song phần cứng, khiến độ trễ của batch bằng tổng thời gian của từng bước riêng lẻ thay vì bằng `max(latency)`.

Mục tiêu Phase 11A là nâng cấp `TaskExecutionEngine` thành **True Concurrent DAG Executor** với các ràng buộc bất biến:
1. **Thực thi song song thực sự:** Sử dụng `concurrent.futures.ThreadPoolExecutor` để thực thi đồng thời các bước độc lập trong cùng một tầng DAG cut.
2. **Ngữ nghĩa Dependency bất biến:** Bước phụ thuộc ở tầng sau (`depends_on`) **tuyệt đối không chạy** trước khi toàn bộ các bước cha hoàn thành và đạt trạng thái `SUCCEEDED`.
3. **Thread-safety & Context Isolation:** Mỗi worker thread sở hữu bản sao snapshot độc lập của `ephemeral_context` và `collected_evidence`, loại bỏ hoàn toàn race-condition và race-mutation.
4. **Deterministic Merge & Failure Cascade:** Thu thập và sáp nhập kết quả/bằng chứng tập trung tại main thread theo thứ tự `ready_steps` xác định, độc lập với thứ tự hoàn thành của các worker threads.
5. **Fail-Closed Audit Invariant:** Các lỗi nghiêm trọng về mật mã và lưu trữ nhật ký (`AuditPersistenceError`, `AuditChainIntegrityError`) lập tức ngắt toàn bộ tiến trình fail-closed, không bị nuốt bởi worker try-except.
6. **Graceful Timeout & Bounded Worker Pool:** Hỗ trợ giới hạn `max_workers` (mặc định 4) và hủy bỏ sạch (`shutdown(cancel_futures=True)`) khi hết thời gian chạy.

---

## 2. KIẾN TRÚC VÀ CẢI TIẾN KỸ THUẬT

### 2.1. Cấu trúc Điều phối Song song (`packages/orchestrator/executor.py`)

- **Worker Context Isolation:**
  Trước khi đưa batch các bước vào pool, main thread tạo shallow snapshot của context và bằng chứng:
  ```python
  context_snapshot = dict(ephemeral_context)
  evidence_snapshot = dict(collected_evidence)
  ```
  Mỗi worker được cấp dictionary riêng (`w_ctx`, `w_ev`). Bất kỳ thay đổi tạm thời nào trong worker không gây xung đột tới các worker song song khác.

- **Đồng bộ và Hợp nhất Kết quả (Central Deterministic Coordination):**
  Main thread chờ batch hoàn thành với timeout quy định:
  ```python
  done, not_done = concurrent.futures.wait(
      step_futures.values(),
      timeout=batch_timeout,
      return_when=concurrent.futures.ALL_COMPLETED,
  )
  ```
  Nếu có worker ném `AuditPersistenceError` hoặc `AuditChainIntegrityError`, ngoại lệ lập tức được re-raise để đảm bảo fail-closed.
  Sau đó, bằng chứng và context từ các bước thành công được hợp nhất tuần tự theo đúng thứ tự `ready_steps` đã định nghĩa trên DAG.

- **Bảo toàn Kết quả Sibling khi có Thất bại (Failure Containment):**
  Khi một worker trong batch thất bại, output và bằng chứng của các worker anh em (sibling) đã thành công vẫn được giữ nguyên vẹn trong `collected_evidence` và metadata của plan, trong khi nhánh phụ thuộc vào bước lỗi bị cascade `BLOCKED`.

- **Thread-safe Resource Protection:**
  Bổ sung `self._plan_lock = threading.Lock()` để bảo vệ việc ghi `plan.metadata` (`persistence_errors`, `audit_errors`) và `self._repo_lock = threading.Lock()` bảo vệ thao tác lưu repository ngoại trừ lock nội tại của backend.

---

## 3. BẰNG CHỨNG KIỂM CHỨNG ĐỘC LẬP (9 REGRESSION TESTS)

Tập test mới được xây dựng tại [`tests/test_concurrent_executor.py`](file:///D:/Terra_ai/terra-trace/tests/test_concurrent_executor.py) gồm 9 kịch bản kiểm chứng khắt khe:

1. **`test_independent_steps_truly_overlap_execution_time` (PASS):**
   - Sử dụng primitive đồng bộ `threading.Barrier(2, timeout=4.0)`.
   - Nếu thực thi tuần tự, Bước 1 sẽ treo và timeout tại `barrier.wait()` do Bước 2 chưa được khởi động.
   - Khi chạy song song trên ThreadPoolExecutor, 2 worker cùng chạm barrier đồng thời trong 29ms và hoàn thành. Khoảng thời gian bắt đầu/kết thúc giao nhau: `max(t1_start, t2_start) < min(t1_end, t2_end)`.
2. **`test_dependent_steps_only_start_after_all_parents_succeed` (PASS):**
   - Bước phụ thuộc tầng 1 kiểm tra trạng thái cha ngay khi bắt đầu chạy: xác nhận cả 2 bước cha đã `SUCCEEDED` và output đã có trong context.
3. **`test_worker_failure_does_not_lose_sibling_worker_results` (PASS):**
   - Một worker thành công sinh bằng chứng `EV-SIBLING-01`, worker còn lại thất bại. Kết quả và bằng chứng của worker thành công được bảo toàn đầy đủ.
4. **`test_evidence_deduplication_and_provenance_integrity` (PASS):**
   - 4 workers song song tạo bản ghi bằng chứng trùng lặp và duy nhất. Hệ thống lưu thành công 3 bản ghi phân biệt, deduplicate chuẩn xác, và ánh xạ đúng `provenance_evidence_ids`.
5. **`test_policy_gate_still_blocks_unauthorized_tools_concurrently` (PASS):**
   - Tool ngoài allowlist bị chặn fail-closed ngay cả khi chạy đồng thời với tool hợp lệ.
6. **`test_audit_fail_closed_under_concurrency` (PASS):**
   - `AuditChainIntegrityError` phát sinh trong luồng con nổi lên main thread và dừng toàn bộ hệ thống fail-closed.
7. **`test_timeout_enforcement_aborts_running_workers` (PASS):**
   - Worker chạy 3.0s với timeout 0.5s bị ngắt ngay lập tức, chuyển trạng thái `BLOCKED`, trả về trong 1.01s (không treo cả test suite).
8. **`test_worker_pool_concurrency_bounding_and_clean_shutdown` (PASS):**
   - Cấu hình `max_workers=2` với 4 bước song song. Đồng hồ đo số worker hoạt động cực đại ghi nhận chính xác `<= 2`.
9. **`test_deterministic_ordering_independent_of_worker_completion_time` (PASS):**
   - Bước chạy chậm hoàn thành sau bước chạy nhanh nhưng kết quả context và thứ tự steps trong plan luôn cố định xác định.

---

## 4. KẾT QUẢ ĐO LƯỜNG VÀ TÍNH TOÀN VẸN HỆ THỐNG

### 4.1. Toàn bộ Pytest Suite
```
tests/test_concurrent_executor.py: 9 passed in 1.40s
Full Pytest Suite: 444 passed in 43.99s (tăng từ 435 -> 444 tests, 0 failed, 0 errors)
```

### 4.2. Phase 10 Reasoning Benchmark
```
python scripts/run_phase10_benchmark.py --mode deterministic_offline
Total Cases : 30
Passed      : 30 / 30 (100.0%)
Task Success Rate: 100.0%
Plan Validity Rate: 100.0%
Unwarranted Conclusion Rate: 0.0%
[VERDICT] PHASE 10 BENCHMARK PASSED: All 30 reasoning criteria certified.
```

### 4.3. Release Gate Verification
```
python scripts/release_gate.py
Stage 1: Prompt Registry & SHA-256 Validation                [PASS]
Stage 2: Pydantic Schema Contracts & Invariants             [PASS]
Stage 3: SSRF & URL Validation Guards                        [PASS]
Stage 4: Audit Ledger Cryptographic Chaining & HMAC Checkpt  [PASS]
Stage 5: PostgreSQL 18.6 & pgvector v0.8.6 Environment Gate  [PASS]
Stage 6: Physical Packaging Image OCR Dataset Gate          [BLOCKED] [NO_IMAGES] (Bảo tồn trung thực, không giả mạo)
Stage 7: Automated Pytest Suite Execution                   [PASS] (444 passed in 42.94s)
>>> FINAL RELEASE GATE STATUS: [CONDITIONAL] (Exit Code: 0)
```

---

## 5. BẢO TỒN VÀ TRẠNG THÁI REPOSITORY

- **Branch:** `master`
- **HEAD Commit:** `363e99b27102d5a142a8241d2dc8033d59778b60` (Bảo toàn tuyệt đối, không commit/push).
- **Tracked Files:** Đúng 11 file baseline được bảo tồn nguyên vẹn.
- **Không có dữ liệu tổng hợp:** Stage 6 tiếp tục được báo cáo chính xác `[NO_IMAGES]` theo chuẩn Release Gate.

