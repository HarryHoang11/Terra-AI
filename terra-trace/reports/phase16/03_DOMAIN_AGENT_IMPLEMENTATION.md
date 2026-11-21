# TASK B — DOMAIN AGENT IMPLEMENTATION REPORT
**System:** Terra Trace Multi-Agent Subsystem  
**Module:** `packages/agents/domain/`  
**Phase:** 16 (Multi-Agent Foundation & Grounded LLM Synthesis)  
**Date:** 2026-11-18  

---

## 1. FOUR DOMAIN AGENTS SPECIFICATION & ARCHITECTURE

Task B delivers four genuinely independent, independently executable domain intelligence agents. Each agent derives from `BaseAgent`, declares its specialized `capabilities`, and executes within its scoped `AgentToolRegistry`.

```
+---------------------------------------------------------------------------------------------------+
|                                     FOUR DOMAIN AGENTS MATRIX                                     |
|                                                                                                   |
|  Agent Class           Domain              Capabilities                   Primary Safe Tools      |
|  -----------------------------------------------------------------------------------------------  |
|  ProductIntelligence   DomainID.PRODUCT    PRODUCT_LOOKUP                 ocr_inspection          |
|  Agent                                     PACKAGING_OCR                  rag_retrieval           |
|                                                                           hybrid_retrieval        |
|                                                                                                   |
|  Environmental         DomainID.ENVIRONMENT ENVIRONMENTAL_MONITORING       hybrid_retrieval        |
|  IntelligenceAgent                                                        rag_retrieval           |
|                                                                           cross_domain_reasoning  |
|                                                                                                   |
|  Substance             DomainID.SUBSTANCE  CHEMICAL_TOXICOLOGY            exposure_assessment     |
|  IntelligenceAgent                         EXPOSURE_CALCULATION           risk_assessment         |
|                                                                           rag_retrieval           |
|                                                                                                   |
|  SyntheticClinical     DomainID.HEALTH     SYNTHETIC_CLINICAL_ANALYSIS    hybrid_retrieval        |
|  IntelligenceAgent                                                        cross_domain_reasoning  |
|                                                                           policy_check            |
+---------------------------------------------------------------------------------------------------+
```

---

## 2. DOMAIN-SPECIFIC RESPONSIBILITIES & SAFEGUARDS

### 2.1. Product Intelligence Agent (`ProductIntelligenceAgent`)
- **Location:** `packages/agents/domain/product.py`
- **Capabilities:**
  - Multimodal packaging OCR processing (`ocr_inspection`).
  - Barcode and batch lot identification and verification.
  - Active recall notice lookup in the authoritative ledger (`rag_retrieval`).
  - Strict absence-of-recall disclaimer: never asserts a product was "never recalled" merely because zero records matched the query.

### 2.2. Environmental Intelligence Agent (`EnvironmentalIntelligenceAgent`)
- **Location:** `packages/agents/domain/environmental.py`
- **Capabilities:**
  - Ambient air (PM2.5, PM10) and water monitoring telemetry analysis.
  - Verification against national standards (QCVN 05:2023/BTNMTE, QCVN 01-1:2018/BYT).
  - Flags regulatory exceedances as `AgentFinding` warnings.

### 2.3. Substance Intelligence Agent (`SubstanceIntelligenceAgent`)
- **Location:** `packages/agents/domain/substance.py`
- **Capabilities:**
  - Resolves chemical entities to canonical CAS and IUPAC identifiers.
  - Retrieves authoritative reference guidance (ADI, TDI, RfD) from WHO JECFA, EPA IRIS, EFSA.
  - Performs closed-form EPA/WHO intake dose and Hazard Quotient (HQ) calculations:
    $$\text{HQ} = \frac{\text{Daily Dose}}{\text{Reference Dose (RfD)}}$$
  - Evaluates measurement discordance and classifies toxicological risk.

### 2.4. Synthetic Clinical Intelligence Agent (`SyntheticClinicalIntelligenceAgent`)
- **Location:** `packages/agents/domain/synthetic_clinical.py`
- **Capabilities & Strict Invariants:**
  - Operates exclusively on synthetic clinical/epidemiological datasets.
  - **Zero Clinical Diagnosis:** Automatically rejects diagnosis or prescription requests fail-closed (`AgentLifecycleStatus.REJECTED`).
  - **Multi-Tenant Privacy:** Rejects cross-user health record requests unless `context.user_id == record.user_id`.
  - **Mandatory Medical Disclaimer:** Injects non-bypassable statutory disclaimers on all health-related findings.
