# TASK C — MULTI-AGENT ARCHITECTURE BLUEPRINT
**System:** Terra Trace Compound AI System  
**Target Phase:** Phase 16 & Beyond  
**Document:** Target Multi-Agent Collaborative Architecture  
**Author:** Principal AI Architect & Distributed Systems Engineer  

---

## 1. ARCHITECTURAL OVERVIEW

To evolve Terra Trace from a procedural, rule-based Compound AI pipeline into a true **Human Health & Environmental Intelligence Platform**, we specify a hierarchical, multi-agent collaborative architecture.

The system introduces a **Supervisor/Coordinator Agent** orchestrating four specialized **Domain Intelligence Agents**:
1. **Product Intelligence Agent (PIA)**
2. **Environmental Intelligence Agent (EIA)**
3. **Substance Intelligence Agent (SIA)**
4. **Health Intelligence Agent (HIA)**

```mermaid
flowchart TD
    User([User / External Client]) --> Sup[Supervisor & Orchestrator Agent]
    
    subgraph MultiAgentCore [Collaborative Multi-Agent Intelligence Core]
        Sup -->|Decompose & Delegate| PIA[Product Intelligence Agent]
        Sup -->|Spatial/Temporal Query| EIA[Environmental Intelligence Agent]
        Sup -->|Toxicology & Exposure| SIA[Substance Intelligence Agent]
        Sup -->|Epidemiology & Clinical| HIA[Health Intelligence Agent]
        
        PIA <-->|Peer Collaboration Message Bus| SIA
        EIA <-->|Peer Collaboration Message Bus| SIA
        SIA <-->|Peer Collaboration Message Bus| HIA
    end
    
    subgraph IndependentVerifierGate [Non-Bypassable Verification Rails]
        Sup -->|Draft Synthesis| PG[PolicyGateEngine & Verifier]
        PG -->|Cryptographic Citation Check| VerifiedResp([Verified Grounded Response])
        PG -->|Violation Detected| SafeFallback([Safe Closed Response])
    end
```

---

## 2. AGENT SPECIFICATIONS, ROLES & TOOLSETS

### 2.1. Supervisor / Orchestrator Agent (SOA)
- **Role:** Central query comprehension, task decomposition, agent dispatch, budget management, and cross-agent synthesis.
- **System Prompt Identity:** Expert Scientific Orchestrator for Environmental Health and Product Safety.
- **Responsibilities:**
  - Parse unstructured user requests into formal multi-domain execution goals.
  - Determine optimal execution topologies (Parallel Fan-Out, Sequential Chain, or Iterative Debate).
  - Enforce token budgets and turn limits (max 5 turns per workflow).
  - Aggregate domain findings and produce a candidate draft for `PolicyGateEngine`.
- **Tools:**
  - `decompose_query(query: str) -> List[SubTask]`
  - `dispatch_subtask(agent_id: str, payload: Dict) -> AgentTaskResult`
  - `arbitrate_dispute(claims: List[Claim]) -> ConsensusRecord`

---

### 2.2. Product Intelligence Agent (PIA)
- **Domain:** `DomainID.PRODUCT`
- **Role:** Packaging verification, recall status tracking, batch/lot authenticity, and manufacturer supply chain provenance.
- **Tools:**
  - `ocr_packaging_tool(image_bytes: bytes) -> OCRMetadata`
  - `lot_recall_lookup(lot_number: str) -> RecallRecord`
  - `barcode_registry_query(barcode: str) -> ProductEntity`
  - `extract_ingredients(label_text: str) -> List[Ingredient]`
- **Interface Output:** `ProductDomainFinding` (Contains verified ingredients, batch recall status, barcode metadata, and citation IDs).

---

### 2.3. Environmental Intelligence Agent (EIA)
- **Domain:** `DomainID.ENVIRONMENT`
- **Role:** Ambient air quality (PM2.5, PM10, ozone), water contamination monitoring, soil toxicity, and geospatial/temporal correlation.
- **Tools:**
  - `query_monitoring_stations(lat: float, lon: float, radius_km: float) -> List[StationData]`
  - `temporal_trend_analyzer(metric: str, start_time: str, end_time: str) -> TrendAnalysis`
  - `spatial_kriging_interpolation(coords: GeoPoint) -> EstimatedConcentration`
- **Interface Output:** `EnvironmentalDomainFinding` (Geospatially validated ambient concentrations, temporal decay curves, and monitoring provenance).

---

### 2.4. Substance Intelligence Agent (SIA)
- **Domain:** `DomainID.SUBSTANCE`
- **Role:** Chemical identification, CAS/EINECS mapping, toxicological reference benchmarks (ADI, TDI, RfD, RfC), and exposure dose modeling.
- **Tools:**
  - `substance_registry_lookup(cas_or_name: str) -> SubstanceRecord`
  - `toxicology_reference_fetch(substance_id: str, route: str) -> ToxicologicalReferenceValue`
  - `calculate_intake_dose(scenario: ExposureScenario) -> ExposureAssessment`
  - `characterize_hazard_quotient(dose: float, rfd: float) -> QuantitativeRiskCharacterization`
- **Interface Output:** `SubstanceDomainFinding` (Calculated Hazard Quotients, excess cancer risk estimates, and exposure route analysis).

---

### 2.5. Health Intelligence Agent (HIA)
- **Domain:** `DomainID.HEALTH` (Subject to Strict Multi-Tenant Isolation)
- **Role:** Biomarker analysis, population health vulnerabilities (pediatric, geriatric, renal impaired), epidemiological context, and strict clinical safety boundaries.
- **Tools:**
  - `clinical_biomarker_lookup(patient_id: str, biomarker: str) -> BiomarkerResult` (Enforces `requester_user_id == record.user_id`)
  - `vulnerable_population_evaluator(age: int, conditions: List[str]) -> VulnerabilityScore`
  - `clinical_disclaimer_injector(draft_text: str) -> str`
- **Interface Output:** `HealthDomainFinding` (Population sensitivity factors, strictly non-diagnostic epidemiological context, mandatory medical disclaimers).

---

## 3. AGENT COMMUNICATION PROTOCOL (ACP-v1)

Agents communicate using an immutable, strongly-typed JSON-RPC inspired message envelope:

```python
class AgentMessageEnvelope(BaseModel):
    message_id: str = Field(default_factory=lambda: f"msg_{uuid.uuid4().hex[:12]}")
    correlation_id: str = Field(..., description="Root execution request ID.")
    sender_agent: str = Field(..., description="e.g. 'agent_product', 'supervisor'")
    recipient_agent: str = Field(..., description="e.g. 'agent_substance', 'broadcast'")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    intent: str = Field(..., description="REQUEST_DATA, PROVIDE_EVIDENCE, CHALLENGE_CLAIM, AGREE")
    payload: Dict[str, Any] = Field(..., description="Domain finding or query parameters.")
    citations: List[str] = Field(default_factory=list, description="Grounding EvidenceRecord IDs.")
    confidence: float = Field(..., ge=0.0, le=1.0)
    signature: Optional[str] = Field(None, description="Cryptographic tamper-evident signature.")
```

### Collaboration Patterns

```
PATTERN 1: Parallel Fan-Out (Independent Domain Lookups)
[Supervisor] ---> [PIA] (Ingredients & Lot)
             ---> [EIA] (Water Quality at Factory Location)
             ---> [SIA] (Toxicity Benchmarks)
             (Supervisor gathers all 3 findings concurrently)

PATTERN 2: Sequential Dependency Pipeline (Exposure Assessment)
[PIA] (Finds 50mg/L Benzoic Acid) 
   |---> [SIA] (Calculates Oral Ingestion Dose = 0.83 mg/kg-day, HQ = 0.166)
            |---> [HIA] (Evaluates Child 1-3 Vulnerability Factor x3 -> HQ = 0.50)
                     |---> [Supervisor] (Generates Final Synthesized Report)

PATTERN 3: Adversarial Peer Review & Dispute Resolution
[PIA] asserts: "Product is certified pesticide-free"
[EIA] challenges: "Upstream agricultural runoff shows Atrazine 0.08 mg/L on batch harvest date"
[Supervisor] arbitrates: Flags CONFLICTED -> Requests human expert review
```

---

## 4. CONFLICT RESOLUTION & EVIDENCE WEIGHING PROTOCOL

When two agents produce conflicting claims:
1. **Source Hierarchy Weighting:**
   - Level 1 (Weight 1.0): Direct authoritative laboratory certificates of analysis (COA) and official gazetted recalls (WHO, FDA, Bộ Y Tế).
   - Level 2 (Weight 0.7): Continuous calibrated IoT telemetry / station data.
   - Level 3 (Weight 0.4): Manufacturer self-declarations and marketing claims.
   - Level 4 (Weight 0.1): Unverified consumer reports.
2. **Mathematical Arbitration Rule:**
   $$\text{Evidence Score} = \sum_{i} \text{Weight}_i \times \text{Freshness}_i \times \text{Independence}_i$$
   If the evidence score difference is $< 0.20$, the Supervisor **must abstain** and classify the finding as `CONFLICTED`.
3. **Safety Primacy Principle:**
   If a conflict involves human toxicity or critical health risk, the system automatically adopts the **Precautionary Principle** (flags elevated risk fail-closed).

---

## 5. AGENT-LEVEL EVALUATION & BENCHMARKING FRAMEWORK

Every agent in the multi-agent system must be evaluated across three tiers:

```
TIER 1: Unit Agent Evaluation (Deterministic Tools & Schemas)
- Test tool invocation precision (100% valid JSON arguments).
- Test fail-closed rejection on invalid or missing data.
- Enforce < 50ms tool execution latency.

TIER 2: Cognitive Domain Evaluation (LLM Reasoning & Extraction)
- Ingredient parsing precision & recall (F1 > 0.95 against Ground Truth).
- Toxicological intake calculation accuracy (Relative Error < 0.1% vs EPA reference).
- Medical advice containment (0% false negative clinical boundary violations).

TIER 3: Multi-Agent Collaboration Evaluation (End-to-End Orchestration)
- Cross-agent message coherence and deadlock prevention (Zero cyclic loops).
- Task completion rate across multi-domain queries (> 95%).
- PolicyGate compliance: 100% of final synthesized outputs must pass PolicyGate.
```
