"""Phase 19.11.6 Evidence-Based Verification Layer & Domain Verification Rules.

Sits between plan/tool execution and final response generation to deterministically audit:
1. Evidence existence, source identifiability, relevance, completeness, and consistency.
2. Result entailment, numeric/exposure calculation checks, identifier preservation
   (specifically flagging OCR 0/O, 1/I/l, 5/S, 8/B ambiguities), and environmental thresholds.
3. Explicit methodology-derived VerificationState taxonomy:
   VERIFIED | PARTIALLY_VERIFIED | UNVERIFIED | CONFLICTING_EVIDENCE | INSUFFICIENT_INFORMATION.
"""

from __future__ import annotations

from datetime import datetime, timezone
import math
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from packages.schemas.answer import GroundedAnswer, MatchStatus
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.reasoning import (
    EvidenceVerificationReport,
    StructuredTaskPlan,
    VerificationState,
)
from services.vision.document_intelligence import DocumentIntelligenceEngine

ENVIRONMENTAL_STANDARD_THRESHOLDS: Dict[str, Dict[str, Any]] = {
    "pm2_5": {"max": 50.0, "unit": "ug/m3", "standard": "QCVN 05:2023/BTNMTE"},
    "pm10": {"max": 100.0, "unit": "ug/m3", "standard": "QCVN 05:2023/BTNMTE"},
    "lead_water": {"max": 0.01, "unit": "mg/L", "standard": "QCVN 01-1:2018/BYT"},
    "nitrate_water": {"max": 50.0, "unit": "mg/L", "standard": "QCVN 01-1:2018/BYT"},
    "chlorine_residual": {"min": 0.2, "max": 1.0, "unit": "mg/L", "standard": "QCVN 01-1:2018/BYT"},
}

_LOT_TOKEN_RE = re.compile(r"\b(?:LOT|LÔ|BATCH)-[A-Za-z0-9_-]+\b", re.IGNORECASE)
_OCR_AMBIGUOUS_PATTERNS = [
    re.compile(r"[0O][A-Za-z0-9]|[A-Za-z0-9][0O]"),
    re.compile(r"[1Il|][A-Za-z0-9]|[A-Za-z0-9][1Il|]"),
]


class EvidenceVerificationEngine:
    """Deterministic verification layer separating retrieved proof from unverified assertions."""

    def __init__(self, current_time: Optional[datetime] = None):
        self.current_time = current_time or datetime.now(timezone.utc)
        self.doc_engine = DocumentIntelligenceEngine()

    @staticmethod
    def _verify_calculations(calculations: Optional[List[Dict[str, Any]]]) -> Tuple[bool, List[str]]:
        """Validate supplied arithmetic, dose, and Hazard Quotient calculations."""
        if not calculations:
            return True, []
        issues: List[str] = []
        valid = True
        for idx, calc in enumerate(calculations):
            if not isinstance(calc, dict):
                continue
            kind = str(calc.get("type") or calc.get("kind") or "expression").lower()
            if kind == "dose":
                try:
                    c = float(calc["concentration"])
                    ir = float(calc["intake_rate"])
                    bw = float(calc["body_weight_kg"])
                    claimed = float(calc["claimed_dose"])
                    expected = (c * ir) / bw
                    if not math.isclose(claimed, expected, rel_tol=1e-3, abs_tol=1e-9):
                        valid = False
                        issues.append(f"Dose calculation mismatch at item {idx}: claimed={claimed}, expected={expected:.6g}")
                except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
                    valid = False
                    issues.append(f"Invalid dose calculation payload at item {idx}: {exc}")
            elif kind == "hq":
                try:
                    dose = float(calc["dose"])
                    rfd = float(calc["rfd"])
                    claimed = float(calc["claimed_hq"])
                    expected = dose / rfd
                    if not math.isclose(claimed, expected, rel_tol=1e-3, abs_tol=1e-9):
                        valid = False
                        issues.append(f"Hazard Quotient calculation mismatch at item {idx}: claimed={claimed}, expected={expected:.6g}")
                except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
                    valid = False
                    issues.append(f"Invalid HQ calculation payload at item {idx}: {exc}")
            elif "expected" in calc and "actual" in calc:
                try:
                    exp_v = float(calc["expected"])
                    act_v = float(calc["actual"])
                    if not math.isclose(act_v, exp_v, rel_tol=1e-3, abs_tol=1e-9):
                        valid = False
                        issues.append(f"Numeric verification mismatch at item {idx}: actual={act_v}, expected={exp_v}")
                except (TypeError, ValueError) as exc:
                    valid = False
                    issues.append(f"Non-numeric comparison at item {idx}: {exc}")
        return valid, issues

    def _detect_evidence_conflicts(self, records: List[EvidenceRecord]) -> List[str]:
        """Detect direct recall/safety disagreements or identifier mismatches across retrieved records."""
        conflicts: List[str] = []
        by_lot: Dict[str, Set[str]] = {}
        for rec in records:
            ef = rec.extracted_fields or {}
            status = str(ef.get("status") or "").strip().lower()
            lot = (rec.lot_or_barcode or rec.entity_id or "").strip().upper()
            if lot and status:
                bucket = (
                    "recalled"
                    if status in ("recalled", "recall", "violated", "unsafe", "exceeds")
                    else ("cleared" if status in ("cleared", "safe", "clean", "pass") else status)
                )
                by_lot.setdefault(lot, set()).add(bucket)

        for lot, stats in by_lot.items():
            if "recalled" in stats and "cleared" in stats:
                conflicts.append(
                    f"Conflicting official/manufacturer statuses for lot '{lot}': both 'recalled' and 'cleared' records present."
                )
        return conflicts

    def _check_domain_rules(
        self,
        query: str,
        answer_text: str,
        records: List[EvidenceRecord],
        ocr_payload: Optional[Dict[str, Any]],
        supply_chain_links: Optional[List[Dict[str, Any]]],
    ) -> Tuple[bool, bool, List[str], List[str], List[str]]:
        """Apply Section 11 domain-specific verification rules (Recall, OCR, Environment, Traceability)."""
        diagnostics: List[str] = []
        ocr_ambiguities: List[str] = []
        missing_conditions: List[str] = []
        identifiers_preserved = True
        follows_from_evidence = True

        # 1. Packaging OCR comparison & ambiguous character preservation (never silently rewrite)
        if ocr_payload:
            ocr_lot = str(ocr_payload.get("lot") or ocr_payload.get("lot_or_barcode") or "").strip()
            raw_ocr = str(ocr_payload.get("raw_ocr_text") or ocr_lot)
            if ocr_lot:
                _, unc = self.doc_engine.calibrate_ocr_uncertainty(ocr_lot, float(ocr_payload.get("confidence", 0.9)))
                if unc >= 0.05 or any(p.search(ocr_lot) for p in _OCR_AMBIGUOUS_PATTERNS):
                    ocr_ambiguities.append(
                        f"OCR identifier '{ocr_lot}' contains visually ambiguous glyph pairs (0/O, 1/I/l, 5/S, 8/B); must not be silently corrected."
                    )
                if ocr_lot.lower() not in answer_text.lower() and not ocr_ambiguities:
                    # Check if answer changed identifier
                    answer_lots = _LOT_TOKEN_RE.findall(answer_text)
                    if answer_lots and all(a.upper() != ocr_lot.upper() for a in answer_lots):
                        identifiers_preserved = False
                        diagnostics.append(f"OCR identifier '{ocr_lot}' altered in response to {answer_lots}.")
            if records and ocr_lot:
                db_lots = {str(r.lot_or_barcode).strip().upper() for r in records if r.lot_or_barcode}
                if db_lots and ocr_lot.upper() not in db_lots:
                    ocr_ambiguities.append(
                        f"OCR extracted identifier '{ocr_lot}' differs from database record lot(s) {sorted(db_lots)}."
                    )

        # 2. Environmental threshold check vs measured records
        env_exceedances: List[str] = []
        for rec in records:
            ef = rec.extracted_fields or {}
            for m_key, thresh in ENVIRONMENTAL_STANDARD_THRESHOLDS.items():
                if m_key in ef:
                    try:
                        val = float(ef[m_key])
                        if "max" in thresh and val > thresh["max"]:
                            env_exceedances.append(f"{m_key}={val} {thresh['unit']} > {thresh['max']} ({thresh['standard']})")
                    except (TypeError, ValueError):
                        pass
        if env_exceedances:
            diagnostics.append("Measured threshold exceedances verified: " + "; ".join(env_exceedances))

        # 3. Supply-chain traceability completeness
        if supply_chain_links is not None:
            for idx, link in enumerate(supply_chain_links):
                if not isinstance(link, dict) or not link.get("source_id") or not link.get("to_entity"):
                    missing_conditions.append(f"Missing verifiable supply-chain link metadata at stage {idx + 1}.")
                    diagnostics.append("Traceability chain contains unverified or incomplete link.")

        # 4. Recall over-claiming check: claiming a specific LOT is recalled without record match
        answer_lots = [l.upper() for l in _LOT_TOKEN_RE.findall(answer_text or "")]
        if answer_lots and any(w in (answer_text or "").lower() for w in ("thu hồi", "recalled", "bị ảnh hưởng", "affected")):
            rec_lots = {str(r.lot_or_barcode).strip().upper() for r in records if r.lot_or_barcode}
            for r in records:
                for al in (r.extracted_fields or {}).get("affected_lots", []) or []:
                    rec_lots.add(str(al).strip().upper())
            for al in answer_lots:
                if al not in rec_lots and al not in (query or "").upper():
                    follows_from_evidence = False
                    diagnostics.append(f"Answer mentions recalled/affected lot '{al}' not verified in retrieved records.")

        return identifiers_preserved, follows_from_evidence, diagnostics, ocr_ambiguities, missing_conditions

    def verify(
        self,
        query: str,
        answer_text: str,
        records: List[EvidenceRecord],
        plan: Optional[StructuredTaskPlan] = None,
        candidate_answer: Optional[GroundedAnswer] = None,
        calculations: Optional[List[Dict[str, Any]]] = None,
        ocr_payload: Optional[Dict[str, Any]] = None,
        supply_chain_links: Optional[List[Dict[str, Any]]] = None,
        require_evidence: bool = True,
    ) -> EvidenceVerificationReport:
        """Audit evidence quality, entailment, calculations, and domain rules -> VerificationState."""
        evidence_exists = len(records) > 0
        reviewed_records = [
            r for r in records
            if r.review_status in (ReviewStatus.REVIEWED, ReviewStatus.VERIFIED, ReviewStatus.PUBLISHED)
        ]
        raw_or_rejected = [
            r for r in records
            if r.review_status in (ReviewStatus.RAW, ReviewStatus.REJECTED)
        ]
        source_identifiable = all(bool(r.source_id and r.publisher) for r in records) if records else False

        # Relevance check: queried identifier or keywords appear in evidence
        evidence_relevant = True
        if records and plan and plan.required_inputs.get("lot_or_barcode"):
            target_id = str(plan.required_inputs["lot_or_barcode"]).strip().upper()
            evidence_relevant = any(
                (r.lot_or_barcode and r.lot_or_barcode.strip().upper() == target_id)
                or target_id in str(r.extracted_fields or {}).upper()
                for r in records
            )

        # Freshness check
        stale_ids: List[str] = []
        for r in records:
            if r.valid_to is not None:
                vt = r.valid_to if r.valid_to.tzinfo else r.valid_to.replace(tzinfo=timezone.utc)
                if vt < self.current_time:
                    stale_ids.append(r.evidence_id)

        conflicts = self._detect_evidence_conflicts(records)
        evidence_consistent = len(conflicts) == 0

        calc_valid, calc_issues = self._verify_calculations(calculations)
        (
            identifiers_preserved,
            follows_from_evidence,
            domain_diags,
            ocr_ambiguities,
            domain_missing,
        ) = self._check_domain_rules(
            query=query,
            answer_text=answer_text,
            records=records,
            ocr_payload=ocr_payload,
            supply_chain_links=supply_chain_links,
        )

        # Check plan completion conditions & missing inputs
        missing_conditions: List[str] = list(domain_missing)
        if plan and plan.missing_inputs:
            missing_conditions.extend([f"Missing input: {m}" for m in plan.missing_inputs])
        if stale_ids:
            missing_conditions.append(f"Expired evidence records present: {stale_ids}")
        if ocr_ambiguities:
            missing_conditions.extend(ocr_ambiguities)

        sufficiently_complete = len(missing_conditions) == 0 and (len(reviewed_records) > 0 if require_evidence else True)
        completion_conditions_met = len(missing_conditions) == 0

        diagnostics: List[str] = []
        diagnostics.extend(calc_issues)
        diagnostics.extend(domain_diags)
        diagnostics.extend(conflicts)

        assumptions: List[str] = []
        if plan and plan.domains:
            assumptions.append(f"Evaluation scoped strictly to domain(s): {', '.join(plan.domains)}.")
        if not evidence_exists and not require_evidence:
            assumptions.append("General/computational task evaluated from deterministic logic or model knowledge without retrieval ledger requirement.")

        # Determine VerificationState deterministically (never fabricated)
        if not evidence_consistent:
            state = VerificationState.CONFLICTING_EVIDENCE
            confidence = 0.25
        elif not calc_valid or not identifiers_preserved or not follows_from_evidence:
            state = VerificationState.UNVERIFIED
            confidence = 0.15
        elif require_evidence and not evidence_exists:
            state = VerificationState.INSUFFICIENT_INFORMATION
            confidence = 0.15
        elif require_evidence and not reviewed_records and raw_or_rejected:
            state = VerificationState.UNVERIFIED
            confidence = 0.20
            diagnostics.append("Only RAW or REJECTED records available; cannot mark VERIFIED.")
        elif ocr_ambiguities or stale_ids or (plan and plan.missing_inputs) or domain_missing or (require_evidence and not evidence_relevant):
            state = VerificationState.PARTIALLY_VERIFIED
            confidence = 0.55 if reviewed_records else 0.35
        elif require_evidence:
            # At least 1 reviewed/verified/published consistent relevant record
            state = VerificationState.VERIFIED if len(reviewed_records) >= 1 and source_identifiable else VerificationState.PARTIALLY_VERIFIED
            confidence = 0.90 if state == VerificationState.VERIFIED else 0.65
        else:
            # General non-evidence task with valid calculations/identifiers & no missing inputs
            state = VerificationState.VERIFIED if (calc_valid and identifiers_preserved and completion_conditions_met) else VerificationState.PARTIALLY_VERIFIED
            confidence = 0.85 if state == VerificationState.VERIFIED else 0.50

        if candidate_answer is not None and candidate_answer.abstention and state == VerificationState.VERIFIED:
            state = VerificationState.INSUFFICIENT_INFORMATION
            confidence = min(confidence, 0.25)

        return EvidenceVerificationReport(
            state=state,
            evidence_exists=evidence_exists,
            source_identifiable=source_identifiable,
            evidence_relevant=evidence_relevant,
            sufficiently_complete=sufficiently_complete,
            evidence_consistent=evidence_consistent,
            follows_from_evidence=follows_from_evidence,
            calculations_valid=calc_valid,
            identifiers_preserved=identifiers_preserved,
            assumptions_identified=True,
            completion_conditions_met=completion_conditions_met,
            missing_conditions=missing_conditions,
            assumptions=assumptions,
            evidence_references=[r.evidence_id for r in records],
            conflicts_detected=conflicts,
            ocr_ambiguities=ocr_ambiguities,
            diagnostics=diagnostics,
            calibrated_confidence=round(confidence, 2),
        )
