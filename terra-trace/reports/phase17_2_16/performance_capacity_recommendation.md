# PERFORMANCE CAPACITY & SCALABILITY RECOMMENDATIONS
**Phase:** 17.2.16  
**Project:** Terra AI / Terra Trace  
**Repository:** `D:\Terra_ai\terra-trace`

---

## 1. Staging Capacity Profile

Based on empirical benchmark data collected over 1,221 requests, Terra Trace's performance profile is characterized as follows:

| Metric | Single Worker (Current Staging) | 4-Worker Cluster (Recommended Target) |
| :--- | :---: | :---: |
| **Sustained Throughput** | 11.5 – 12.2 req/s | 42 – 48 req/s (~2,500 – 2,800 req/min) |
| **P50 Latency (Low Load)** | ~70 ms | ~70 ms |
| **P50 Latency (Peak Concurrent)** | ~667 ms (8 concurrent) | ~175 ms (8 concurrent) |
| **P99 Latency** | < 1,500 ms under high burst | < 450 ms under high burst |
| **Error Rate** | **0.0%** | **0.0%** |
| **Memory Footprint** | ~110 MB RSS per process | ~450 MB RSS total (4 workers) |

---

## 2. Application Hardening & Protection Guardrails

To protect against denial-of-service and unconstrained resource consumption:

1. **Request Payload Limiting:**  
   Enforce a maximum body size of **10 MB** (implemented in `SecurityMiddleware`). Requests exceeding 10 MB are rejected immediately with HTTP 413 `Payload Too Large` before body parsing.
2. **Tenant Rate Limiting:**  
   Apply rate limiting of **60 requests/minute per tenant** for standard verification endpoints and **10 requests/minute** for intensive multimodal OCR uploads.
3. **Database Connection Health:**  
   Set statement timeouts (`SET statement_timeout = '15s'`) on PostgreSQL connection pools to prevent long-running queries from tying up connection slots.
4. **Cloud Run Auto-scaling Thresholds:**  
   Configure Cloud Run instance concurrency to **20** and max instances to **5** for staging, providing seamless auto-scaling up to ~100 concurrent users without connection pool exhaustion.
