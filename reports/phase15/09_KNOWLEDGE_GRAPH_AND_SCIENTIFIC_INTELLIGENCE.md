# TASK F — KNOWLEDGE GRAPH & SCIENTIFIC INTELLIGENCE
**System:** Terra Trace Compound AI System  
**Repository:** `D:\Terra_ai\terra-trace`  
**Phase:** 15 (AI Intelligence Evolution)  
**Date:** 2026-11-18  
**Auditor:** Principal Knowledge Graph Engineer & Scientific AI Architect  

---

## 1. AUDIT OF CURRENT KNOWLEDGE REPRESENTATION

### 1.1. Current State: Flat Records with Ephemeral In-Memory Edge Structs
Knowledge in Terra Trace currently resides in disconnected relational or document tables.
In `packages/schemas/cross_domain.py`, relationships are represented as flat Pydantic structs:

```python
# packages/schemas/cross_domain.py, Lines 24-34:
class RelationshipType(str, Enum):
    CORRELATED_WITH = "correlated_with"
    CONTRADICTS = "contradicts"
    DERIVED_FROM = "derived_from"
    TEMPORALLY_COINCIDENT = "temporally_coincident"
    SPATIALLY_COINCIDENT = "spatially_coincident"

class EvidenceRelationship(BaseModel):
    source_evidence_id: str
    target_evidence_id: str
    relationship_type: RelationshipType
    confidence: float
```

### 1.2. How Relationships Are Constructed
In `services/reasoning/engine.py` (lines 190–210), relationships are created by a simple pairwise nested loop iterating over retrieved evidence:
- It checks if two records share the same `entity_id` or coordinates within a fixed radius.
- If match: it appends an `EvidenceRelationship` struct to an ephemeral list in memory.
- **Deficiencies:**
  1. **No Persistent Graph Storage:** Relationships are destroyed as soon as the API response completes.
  2. **No Multi-Hop Traversal:** The system cannot answer questions like: *"Which packaging facilities source water from groundwater wells located within 5 km of an industrial chemical spill?"*
  3. **No Canonical Entity Resolution:** `"Paracetamol"`, `"Acetaminophen"`, and `"APAP"` are treated as three unrelated entities if CAS numbers are absent.

---

## 2. TARGET SCIENTIFIC KNOWLEDGE GRAPH (SKG) ONTOLOGY

To enable deep cross-domain inference, we specify an enterprise Scientific Knowledge Graph containing **12 Entity Classes** and **9 Primary Relationship Types**:

```
+---------------------------------------------------------------------------------------------------+
|                                SCIENTIFIC KNOWLEDGE GRAPH SCHEMA                                  |
|                                                                                                   |
|  [Product] --------(HAS_BATCH)--------> [Batch / Lot]                                             |
|     |                                         |                                                   |
|     +---(MANUFACTURED_AT)---> [Facility]      +---(CONTAINS)---------> [Ingredient]               |
|                                  |                                          |                     |
|                                  v                                          v                     |
|                            [Geo Region] <---(LOCATED_IN)--- [Substance / Chemical (CAS)]          |
|                                  ^                                          |                     |
|                                  |                                   (EXPOSED_VIA)                |
|                       [Monitoring Station]                                  |                     |
|                                  |                                          v                     |
|                           (MEASURED_AT)                           [Exposure Pathway]              |
|                                  |                                          |                     |
|                                  v                                          v                     |
|                       [Observation / Reading]                      [Population Group]             |
|                                  |                                          |                     |
|                          (EXCEEDS_STANDARD)                        (ASSOCIATED_WITH)              |
|                                  |                                          |                     |
|                                  v                                          v                     |
|                       [Regulatory Standard]                      [Health Endpoint / Effect]       |
+---------------------------------------------------------------------------------------------------+
```

### 2.1. Formal Entity Definitions (12 Types)
1. **Product:** Commercial packaged consumer good (GTIN / Barcode).
2. **Batch / Lot:** Specific factory production run with timestamp and expiration.
3. **Facility / Manufacturer:** Production plant with physical GPS coordinates and licensing IDs.
4. **Ingredient:** Raw food/chemical input listed in formulations.
5. **Substance / Chemical:** Canonical chemical entity with CAS, EC/EINECS, INS, and IUPAC identifiers.
6. **Regulatory Standard:** Official maximum residue limits (MRL), ADI, or AQI standards (QCVN, CODEX, EPA).
7. **Exposure Pathway:** Physical transit mechanism (Ingestion, Inhalation, Dermal absorption).
8. **Health Endpoint / Effect:** Documented clinical or toxicological effect (e.g. hepatotoxicity, dermatitis).
9. **Population Group:** Cohort stratification (Infants 0-1, Pregnant Women, General Adult).
10. **Geographic Region:** Spatial polygon (administrative district, watershed basin, air basin).
11. **Monitoring Station:** Calibrated sensor station or accredited analytical testing laboratory.
12. **Observation / Reading:** Empirical measurement observation linked to cryptographic raw evidence.

### 2.2. Formal Relationship Definitions (9 Types)
1. `(:Batch)-[:HAS_INGREDIENT {ratio: float}]->(:Ingredient)`
2. `(:Ingredient)-[:IDENTIFIED_AS]->(:Substance {cas_number: str})`
3. `(:Product)-[:MANUFACTURED_AT]->(:Facility)`
4. `(:Facility)-[:LOCATED_IN]->(:Geographic Region)`
5. `(:Monitoring Station)-[:LOCATED_IN]->(:Geographic Region)`
6. `(:Observation)-[:MEASURED_AT]->(:Monitoring Station)`
7. `(:Observation)-[:EXCEEDS_STANDARD]->(:Regulatory Standard)`
8. `(:Substance)-[:EXPOSED_VIA {intake_rate: float}]->(:Exposure Pathway)`
9. `(:Substance)-[:ASSOCIATED_WITH_EFFECT {pod: float, pod_type: str}]->(:Health Endpoint)`

---

## 3. GRAPH STORAGE, QUERYING & GRAPHRAG INTEGRATION

### 3.1. Engine Selection: PostgreSQL + Apache AGE
To avoid introducing new external database server infrastructure (such as Neo4j), we specify **Apache AGE (A Graph Extension)** on top of the existing PostgreSQL instance.
- **Benefits:**
  - ACID compliance unified with `pgvector` and the persistent audit ledger.
  - Zero cross-database synchronization lag.
  - Queryable via standard **openCypher**:
    ```cypher
    MATCH (p:Product)-[:MANUFACTURED_AT]->(f:Facility)-[:LOCATED_IN]->(r:GeographicRegion)
    MATCH (obs:Observation)-[:MEASURED_AT]->(s:MonitoringStation)-[:LOCATED_IN]->(r)
    WHERE obs.metric = 'Lead' AND obs.value > 0.01 AND obs.timestamp >= p.production_date
    RETURN p.barcode, f.facility_name, obs.value, obs.evidence_id
    ```

### 3.2. GraphRAG: Subgraph Extraction for Reasoning
When an agent analyzes a complex incident:
1. Identify seed entities (e.g. Barcode `8931234567890`, CAS `7439-92-1`).
2. Execute a 2-hop $k$-neighborhood Cypher extraction to assemble an RDF/JSON-LD subgraph.
3. Linearize the subgraph into structured natural language facts with citation anchors.
4. Inject the linearized subgraph into the LLM reasoning context alongside vector RAG chunks.

---

## 4. SCIENTIFIC INTELLIGENCE & CLINICAL SAFETY BOUNDARIES

### 4.1. Authoritative Toxicology Integrations
The knowledge graph must ingest curated benchmarks from recognized authorities:
- **US EPA IRIS:** Reference Doses (RfD), Reference Concentrations (RfC), and Cancer Slope Factors (CSF).
- **WHO / JECFA:** Acceptable Daily Intakes (ADI) for food additives and contaminants.
- **EFSA OpenFoodTox:** Chemical hazards and toxicological point-of-departure (POD / BMDL10) data.
- **Bộ Y Tế / QCVN:** Vietnam National Technical Regulations on food safety and drinking water quality.

### 4.2. Correlation vs Causality: Invariant Epistemic Rule
To prevent ungrounded alarmism or liability:
$$\text{Spatial / Temporal Correlation} \neq \text{Etiological Causality}$$
- **Invariant Policy:** The platform strictly prohibits asserting causal links between environmental readings and individual clinical outcomes without direct biomarker evidence and toxicokinetic modeling.
- The system emits structured correlation notices:
  *`"Tồn tại mối tương quan không gian và thời gian giữa chỉ số PM2.5 vượt ngưỡng và số ca nhập viện đường hô hấp, tuy nhiên dữ liệu chưa đủ để khẳng định mối quan hệ nhân quả y khoa."`*

### 4.3. Non-Bypassable Clinical Disclaimer Guardrail
Every generated response involving human exposure or health endpoints must append the non-bypassable statutory disclaimer verified by `AIMedicalDisclaimerEnforcer`:
> *"THÔNG TIN ĐÁNH GIÁ RỦI RO ĐỊNH LƯỢNG MANG TÍNH THAM KHẢO KHOA HỌC. HỆ THỐNG KHÔNG CUNG CẤP CHẨN ĐOÁN Y KHOA HOẶC KHUYẾN NGHỊ ĐIỀU TRỊ BỆNH. KHI CÓ DẤU HIỆU BỆNH LÝ, NGƯỜI DÙNG CẦN THAM KHẢO Ý KIẾN BÁC SĨ HOẶC CHUYÊN GIA Y TẾ."*
