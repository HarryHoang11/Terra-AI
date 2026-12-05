"""Deterministic Policy Gate Engine for Terra AI (terra-trace).

Executes independent of LLM decisions. Programmatically validates candidate answers
against the trusted evidence ledger, enforces citation integrity, detects lot/barcode mismatches,
audits source-specific TTL windows, validates URLs, and halts publication of unsupported claims.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import re
from typing import Any, Dict, List, Optional, Set
from pydantic import BaseModel, ConfigDict, Field

from packages.schemas.answer import GroundedAnswer, MatchStatus
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.verification import (
    IssueCode,
    IssueSeverity,
    PublicationRecommendation,
    VerificationChecks,
    VerificationIssue,
    VerificationResult,
    VerifierDecision,
)
from packages.security.url_validator import SecureURLValidator

DEFAULT_ALLOWLISTED_TOOLS: Set[str] = {
    "rag_retrieval",
    "ocr_inspection",
    "web_search_fetcher",
    "policy_check",
}

# Dangerous substrings / shell patterns for argument inspection
DANGEROUS_ARGUMENT_PATTERNS = [
    ";", "&&", "||", "`", "$(", "${",
    "/bin/sh", "/bin/bash", "cmd.exe", "powershell",
    "subprocess", "popen", "eval(", "exec(",
    "169.254.169.254", "localhost", "127.0.0.1",
]


class PolicyActionCheckResult(BaseModel):
    """Result of pre-execution Tier 1 Policy Gate validation for controlled actions."""
    model_config = ConfigDict(extra="forbid")

    allowed: bool = Field(..., description="True if action satisfies all security and policy constraints.")
    tool_name: str = Field(..., description="Target tool name.")
    reason: Optional[str] = Field(default=None, description="Diagnostic explanation if action is rejected.")
    violations: List[str] = Field(default_factory=list, description="Specific policy violations detected.")

# Source-specific freshness TTL policies (Section 5.2)
SOURCE_FRESHNESS_TTL: Dict[str, timedelta] = {
    "weather_signal": timedelta(hours=24),
    "environmental_signal": timedelta(days=7),
    "river_sensor_telemetry": timedelta(hours=48),
    "water_quality": timedelta(days=7),
    "product_catalog": timedelta(days=90),
    "recall_notice": timedelta(days=365),
}


class PolicyGateEngine:
    """Deterministic, code-level policy enforcement engine.
    
    Guarantees:
    - Never trusts LLM self-reporting; independently inspects evidence registry.
    - Halts publication if a critical defect exists (can_publish = False).
    - Blocks candidate answers citing non-existent or fabricated evidence IDs.
    - Enforces ReviewStatus: rejected or raw records cannot back published conclusions.
    - Blocks candidate answers that misattribute recall status across differing lot numbers or barcodes.
    - Enforces source-specific freshness TTL even when valid_to is null.
    - Blocks unvalidated/SSRF source URLs.
    - Prohibits confusing absence of recall records with proof of non-recall.
    - Fails closed on any unexpected exception.
    """

    def __init__(
        self,
        current_time: Optional[datetime] = None,
        url_validator: Optional[SecureURLValidator] = None,
        allowlisted_tools: Optional[Set[str]] = None,
    ):
        self.current_time = current_time or datetime.now(timezone.utc)
        self.url_validator = url_validator or SecureURLValidator()
        self.allowlisted_tools = allowlisted_tools

    def check_action_policy(
        self,
        tool_name: str,
        tool_input: Dict[str, Any],
        context: Optional[Dict[str, Any]] = None,
        tool_registry: Optional[Any] = None,
        allowlisted_tools: Optional[Set[str]] = None,
    ) -> PolicyActionCheckResult:
        """Evaluate pre-execution constraints on a controlled tool action.
        
        Guarantees:
        - Tool must be registered in tool_registry (if registry supplied).
        - Tool must be in allowlisted_tools or safe tool registry.
        - Tool arguments are inspected for command injection, shell escapes, or SSRF payloads.
        - Model-generated authority elevation flags are rejected fail-closed.
        """
        violations: List[str] = []

        # 1. Tool Registration Check
        if tool_registry is not None and hasattr(tool_registry, "has_tool"):
            if not tool_registry.has_tool(tool_name):
                return PolicyActionCheckResult(
                    allowed=False,
                    tool_name=tool_name,
                    reason=f"Tool '{tool_name}' is not in allowed tool registry.",
                    violations=["UNREGISTERED_TOOL"],
                )

        # 2. Prohibited Security Categories Check
        prohibited_tool_keywords = ["unauthorized", "unapproved", "shell", "bash", "cmd", "powershell", "os_"]
        if tool_name.lower() in ("eval", "exec", "system", "sh") or any(kw in tool_name.lower() for kw in prohibited_tool_keywords):
            return PolicyActionCheckResult(
                allowed=False,
                tool_name=tool_name,
                reason=f"Tool '{tool_name}' is in prohibited security category.",
                violations=["UNAUTHORIZED_TOOL"],
            )

        # 3. Explicit Tool Allowlist Check (if configured)
        effective_allowlist = allowlisted_tools or self.allowlisted_tools
        if effective_allowlist is not None:
            if tool_name not in effective_allowlist:
                return PolicyActionCheckResult(
                    allowed=False,
                    tool_name=tool_name,
                    reason=f"Tool '{tool_name}' is not in approved tool allowlist {sorted(list(effective_allowlist))}.",
                    violations=["UNAUTHORIZED_TOOL"],
                )

        # 3b. Domain-Aware Tool Allowlist Check (Phase 12B)
        if context and "domain" in context:
            domain_val = context["domain"]
            domain_reg = context.get("domain_registry")
            if domain_reg is None:
                from packages.schemas.domain import create_default_domain_registry
                domain_reg = create_default_domain_registry()
            try:
                if not domain_reg.is_tool_allowed(domain_val, tool_name):
                    return PolicyActionCheckResult(
                        allowed=False,
                        tool_name=tool_name,
                        reason=f"Tool '{tool_name}' is not permitted in domain '{domain_val}'.",
                        violations=["UNAUTHORIZED_TOOL_FOR_DOMAIN"],
                    )
            except Exception as d_err:
                return PolicyActionCheckResult(
                    allowed=False,
                    tool_name=tool_name,
                    reason=f"Domain policy validation failed: {d_err}",
                    violations=["UNREGISTERED_DOMAIN"],
                )

        # 4. Model-Generated Authority Refusal (Never trust model elevation claims)
        merged_args = dict(tool_input)
        if context:
            for k in ["override_policy", "admin_override", "llm_authorized", "skip_verification"]:
                if k in context:
                    merged_args[k] = context[k]

        elevation_keys = {"override_policy", "admin_override", "llm_authorized", "skip_verification"}
        if any(k in merged_args for k in elevation_keys):
            return PolicyActionCheckResult(
                allowed=False,
                tool_name=tool_name,
                reason="Model-generated elevation flags cannot grant execution authority.",
                violations=["UNAUTHORIZED_ELEVATION"],
            )

        # 4. Dangerous Argument & Injection Inspection
        def _scan_val(v: Any) -> Optional[str]:
            if isinstance(v, str):
                v_lower = v.lower()
                for pat in DANGEROUS_ARGUMENT_PATTERNS:
                    if pat in v_lower:
                        return pat
            elif isinstance(v, dict):
                for subv in v.values():
                    found = _scan_val(subv)
                    if found:
                        return found
            elif isinstance(v, list):
                for item in v:
                    found = _scan_val(item)
                    if found:
                        return found
            return None

        for k, v in tool_input.items():
            # For query_text or text inputs, allow standard search queries, but block explicit shell syntax
            if k in ("query_text", "lot_or_barcode", "target_lot", "image_path"):
                if isinstance(v, str):
                    for pat in ["/bin/sh", "/bin/bash", "cmd.exe", "powershell", "subprocess", "rm -rf", "169.254.169.254"]:
                        if pat in v.lower():
                            violations.append(f"DANGEROUS_ARGUMENT:{pat}")
                            return PolicyActionCheckResult(
                                allowed=False,
                                tool_name=tool_name,
                                reason=f"Tool argument '{k}' contains prohibited security token '{pat}'.",
                                violations=violations,
                            )
            else:
                pat = _scan_val(v)
                if pat:
                    violations.append(f"DANGEROUS_ARGUMENT:{pat}")
                    return PolicyActionCheckResult(
                        allowed=False,
                        tool_name=tool_name,
                        reason=f"Tool argument '{k}' contains prohibited security token '{pat}'.",
                        violations=violations,
                    )

        # 5. URL & SSRF Validation
        url_candidates = []
        for url_key in ("url", "target_url", "source_url"):
            if url_key in tool_input and isinstance(tool_input[url_key], str):
                url_candidates.append(tool_input[url_key])

        for url_str in url_candidates:
            url_res = self.url_validator.validate_url(url_str, resolve_dns=False)
            if not url_res.is_valid:
                violations.append("SSRF_TARGET_BLOCKED")
                return PolicyActionCheckResult(
                    allowed=False,
                    tool_name=tool_name,
                    reason=f"URL argument failed security validation: {url_res.reason}",
                    violations=violations,
                )

        return PolicyActionCheckResult(
            allowed=True,
            tool_name=tool_name,
            reason=None,
            violations=[],
        )

    def evaluate(
        self,
        candidate_answer: GroundedAnswer,
        evidence_registry: List[EvidenceRecord],
        user_query_context: Optional[Dict[str, Any]] = None,
        llm_verifier_result: Optional[VerificationResult] = None,
    ) -> VerificationResult:
        """Execute deterministic policy gate checks and produce enforceable audit verdict."""
        try:
            return self._evaluate_internal(
                candidate_answer=candidate_answer,
                evidence_registry=evidence_registry,
                user_query_context=user_query_context,
                llm_verifier_result=llm_verifier_result,
            )
        except Exception as exc:
            # P0 Fail-Closed Invariant: Never allow an unhandled crash or exception to pass
            return VerificationResult(
                schema_version="1.0",
                decision=VerifierDecision.BLOCK,
                issues=[
                    VerificationIssue(
                        issue_code=IssueCode.POLICY_VIOLATION,
                        severity=IssueSeverity.CRITICAL,
                        claim_ids=[],
                        evidence_ids=[],
                        description=f"Policy gate crashed during execution: {type(exc).__name__}: {exc}",
                        remediation="Investigate policy gate execution failure. Publication halted fail-closed.",
                    )
                ],
                checks=VerificationChecks(
                    citation_integrity=False,
                    claim_support=False,
                    identifier_integrity=False,
                    temporal_integrity=False,
                    source_integrity=False,
                    scope_integrity=False,
                ),
                publication_recommendation=PublicationRecommendation.BLOCK,
                summary=f"Policy Gate FAILED CLOSED due to internal exception: {exc}",
            )

    def _evaluate_internal(
        self,
        candidate_answer: GroundedAnswer,
        evidence_registry: List[EvidenceRecord],
        user_query_context: Optional[Dict[str, Any]] = None,
        llm_verifier_result: Optional[VerificationResult] = None,
    ) -> VerificationResult:
        issues: List[VerificationIssue] = []
        user_query_context = user_query_context or {}

        # Build index of valid evidence records
        registry_index: Dict[str, EvidenceRecord] = {
            record.evidence_id: record for record in evidence_registry
        }

        # -------------------------------------------------------------
        # 1. Citation Existence & Source Review Status Check
        # -------------------------------------------------------------
        citation_integrity = True
        source_integrity = True
        cited_evidence_ids = set()

        for citation in candidate_answer.citations:
            cited_evidence_ids.add(citation.evidence_id)
            record = registry_index.get(citation.evidence_id)
            if not record:
                citation_integrity = False
                issues.append(
                    VerificationIssue(
                        issue_code=IssueCode.UNKNOWN_EVIDENCE_ID,
                        severity=IssueSeverity.CRITICAL,
                        claim_ids=[],
                        evidence_ids=[citation.evidence_id],
                        description=f"Citation references non-existent evidence_id '{citation.evidence_id}'.",
                        remediation="Remove hallucinated citation or ingest source into evidence ledger.",
                    )
                )
            else:
                # Check review status of cited record (Section 4.2 & 5.1)
                if record.review_status == ReviewStatus.REJECTED:
                    source_integrity = False
                    issues.append(
                        VerificationIssue(
                            issue_code=IssueCode.SOURCE_INVALID,
                            severity=IssueSeverity.CRITICAL,
                            claim_ids=[],
                            evidence_ids=[record.evidence_id],
                            description=f"Cited evidence '{record.evidence_id}' has review_status='rejected'.",
                            remediation="Do not cite rejected evidence.",
                        )
                    )
                elif record.review_status == ReviewStatus.RAW:
                    source_integrity = False
                    issues.append(
                        VerificationIssue(
                            issue_code=IssueCode.SOURCE_INVALID,
                            severity=IssueSeverity.CRITICAL,
                            claim_ids=[],
                            evidence_ids=[record.evidence_id],
                            description=f"Cited evidence '{record.evidence_id}' has unreviewed status 'raw'.",
                            remediation="Evidence must be normalized and reviewed before backing published answers.",
                        )
                    )

                # Check URL validity & SSRF protection
                if citation.source_url:
                    url_check = self.url_validator.validate_url(citation.source_url, resolve_dns=False)
                    if not url_check.is_valid:
                        issues.append(
                            VerificationIssue(
                                issue_code=IssueCode.URL_UNVALIDATED,
                                severity=IssueSeverity.CRITICAL,
                                claim_ids=[],
                                evidence_ids=[record.evidence_id],
                                description=f"Citation source_url failed security validation: {url_check.reason}",
                                remediation="Provide verified public URL conforming to security whitelist.",
                            )
                        )

        for claim in candidate_answer.claims:
            for ev_id in claim.evidence_ids:
                if ev_id not in registry_index:
                    citation_integrity = False
                    issues.append(
                        VerificationIssue(
                            issue_code=IssueCode.UNKNOWN_EVIDENCE_ID,
                            severity=IssueSeverity.CRITICAL,
                            claim_ids=[claim.claim_id],
                            evidence_ids=[ev_id],
                            description=f"Claim '{claim.claim_id}' cites non-existent evidence_id '{ev_id}'.",
                            remediation="Every claim must bind to a verified evidence record in the ledger.",
                        )
                    )

        # -------------------------------------------------------------
        # 2. Identifier Integrity: Domain-Scoped Identity Enforcement (Task 1 / FINDING-PG-01)
        # -------------------------------------------------------------
        identifier_integrity = True
        user_lot = user_query_context.get("user_lot")
        user_barcode = user_query_context.get("user_barcode")

        # Extract domain-specific identifiers from context
        user_station = (
            user_query_context.get("user_station")
            or user_query_context.get("station_id")
            or user_query_context.get("station")
        )
        user_cas = (
            user_query_context.get("user_cas")
            or user_query_context.get("cas_number")
            or user_query_context.get("substance_id")
            or user_query_context.get("cas")
        )
        user_patient = (
            user_query_context.get("patient_id")
            or user_query_context.get("subject_id")
            or user_query_context.get("user_patient")
        )

        # Backward compatibility with single-domain tests where station/CAS was passed as user_lot:
        if user_lot:
            raw_lot_upper = str(user_lot).strip().upper()
            if raw_lot_upper.startswith("STATION-") or raw_lot_upper.startswith("TRAM-") or raw_lot_upper.startswith("TRẠM-"):
                if not user_station:
                    user_station = user_lot
                user_lot = None
            elif re.match(r"^(?:CAS[\s:#-]*)?\d{2,7}-\d{2}-\d$", raw_lot_upper, re.IGNORECASE):
                if not user_cas:
                    user_cas = user_lot
                user_lot = None

        def _classify_record_domain(rec: EvidenceRecord) -> str:
            et = getattr(rec, "entity_type", "") or ""
            if hasattr(et, "value"):
                et = et.value
            etype = str(et).lower().strip()
            if any(k in etype for k in ("environment", "station", "sensor", "water", "weather", "air", "soil")):
                return "environmental"
            if any(k in etype for k in ("substance", "toxicolog", "chemical", "hazard", "contaminant", "sds")):
                return "substance"
            if any(k in etype for k in ("clinical", "patient", "health_record", "adverse_event", "trial")):
                return "clinical"
            if any(k in etype for k in ("recall", "product", "packaging", "ocr", "catalog", "batch", "lot", "safety", "notice")):
                return "product"
            if rec.lot_or_barcode:
                val = str(rec.lot_or_barcode).strip().upper()
                if not val.startswith("STATION-") and not val.startswith("TRAM-") and not re.match(r"^(?:CAS[\s:#-]*)?\d{2,7}-\d{2}-\d$", val, re.IGNORECASE):
                    return "product"
            return "generic"

        def _extract_product_identifiers(rec: EvidenceRecord) -> Set[str]:
            """Extract clean, non-empty verifiable product identifiers from an EvidenceRecord."""
            ids: Set[str] = set()
            if rec.lot_or_barcode:
                s = str(rec.lot_or_barcode).strip().upper()
                if s:
                    ids.add(s)
            if rec.entity_id:
                s = str(rec.entity_id).strip().upper()
                if s and not s.startswith("EVID-") and not s.startswith("REC-"):
                    ids.add(s)
            extracted_obj = rec.extracted_fields
            if isinstance(extracted_obj, dict):
                for k in ("lot", "lot_or_barcode", "lot_number", "batch_no", "batch", "barcode", "gtin", "upc"):
                    v = extracted_obj.get(k)
                    if v is not None:
                        s = str(v).strip().upper()
                        if s:
                            ids.add(s)
                aff = extracted_obj.get("affected_lots")
                if isinstance(aff, list):
                    for item in aff:
                        if item is not None:
                            s = str(item).strip().upper()
                            if s:
                                ids.add(s)
                elif isinstance(aff, str):
                    s = aff.strip().upper()
                    if s:
                        ids.add(s)
            return ids

        def _detect_text_domains(text: str) -> Set[str]:
            """Identify domain footprints within a query or claim text."""
            t = (text or "").lower()
            domains = set()
            if any(k in t for k in [
                "lô", "lot", "so lo", "số lô", "barcode", "mã vạch", "gtin", "ean",
                "product", "sản phẩm", "thu hồi", "recalled", "recall", "batch",
                "hạn sử dụng", "hsd", "teether", "toy", "thực phẩm", "mỹ phẩm"
            ]):
                domains.add("product")
            if any(k in t for k in [
                "station", "trạm", "tram", "sensor", "cảm biến", "môi trường", "environmental", "environment",
                "air quality", "không khí", "aqi", "độ đục", "turbidity", "nguồn nước", "chất lượng nước",
                "pm2.5", "pm10", "telemetry", "quan trắc", "water"
            ]):
                domains.add("environmental")
            if any(k in t for k in [
                "cas", "substance", "chemical", "hóa chất", "độc tính", "hazard", "sds", "msds",
                "benzene", "formaldehyde", "acetone", "chất độc", "ppm", "toxic"
            ]):
                domains.add("substance")
            if any(k in t for k in [
                "patient", "bệnh nhân", "clinical", "lâm sàng", "cohort", "adverse event",
                "rash", "symptom", "triệu chứng", "subject", "dosage", "liều"
            ]):
                domains.add("clinical")
            return domains

        # 2a. Domain-Scoped Identifier Verification
        for citation in candidate_answer.citations:
            record = registry_index.get(citation.evidence_id)
            if not record:
                continue

            rec_domain = _classify_record_domain(record)
            extracted = record.extracted_fields or {}

            # PRODUCT DOMAIN VERIFICATION
            if rec_domain == "product" or record.entity_type == "recall_notice":
                # Check for conflicting identifiers inside the record itself
                distinct_lots = set()
                if record.lot_or_barcode and str(record.lot_or_barcode).strip().upper().startswith("LOT"):
                    distinct_lots.add(str(record.lot_or_barcode).strip().upper())
                if isinstance(extracted, dict):
                    for k in ("lot", "lot_number", "batch_no", "batch"):
                        v = extracted.get(k)
                        if v and str(v).strip().upper().startswith("LOT"):
                            distinct_lots.add(str(v).strip().upper())
                if len(distinct_lots) > 1:
                    identifier_integrity = False
                    issues.append(
                        VerificationIssue(
                            issue_code=IssueCode.SOURCE_CONFLICT,
                            severity=IssueSeverity.CRITICAL,
                            claim_ids=[c.claim_id for c in candidate_answer.claims],
                            evidence_ids=[record.evidence_id],
                            description=f"Product evidence record '{record.evidence_id}' contains conflicting lot identifiers: {distinct_lots}.",
                            remediation="Reconcile evidence ingestion to eliminate internal conflicting metadata.",
                        )
                    )

                prod_ids = _extract_product_identifiers(record)

                if user_lot:
                    user_lot_clean = str(user_lot).strip().upper()
                    if record.entity_type == "recall_notice":
                        affected_lots = extracted.get("affected_lots", []) if isinstance(extracted, dict) else []
                        clean_affected = [str(x).strip().upper() for x in affected_lots if x] if isinstance(affected_lots, list) else []
                        is_asserting_recall = any(
                            kw in candidate_answer.summary.lower()
                            for kw in ["recall", "thu hồi", "recalled", "bị thu hồi", "thu hoi"]
                        )
                        if is_asserting_recall and clean_affected and user_lot_clean not in clean_affected:
                            identifier_integrity = False
                            issues.append(
                                VerificationIssue(
                                    issue_code=IssueCode.LOT_MISMATCH,
                                    severity=IssueSeverity.CRITICAL,
                                    claim_ids=[c.claim_id for c in candidate_answer.claims],
                                    evidence_ids=[record.evidence_id],
                                    description=(
                                        f"User queried lot '{user_lot}' is NOT in affected lots {affected_lots} "
                                        f"for recall '{record.entity_id or record.evidence_id}'."
                                    ),
                                    remediation="Do not assert product is recalled. Explicitly state user lot is unaffected.",
                                )
                            )
                    else:
                        # Non-recall product record
                        # FINDING-PG-03: Empty product metadata must fail-closed!
                        if not prod_ids:
                            identifier_integrity = False
                            issues.append(
                                VerificationIssue(
                                    issue_code=IssueCode.LOT_MISMATCH,
                                    severity=IssueSeverity.CRITICAL,
                                    claim_ids=[c.claim_id for c in candidate_answer.claims],
                                    evidence_ids=[record.evidence_id],
                                    description=(
                                        f"Product record '{record.evidence_id}' has missing, empty, or unverified lot/barcode metadata. "
                                        f"Cannot verify queried lot '{user_lot_clean}'."
                                    ),
                                    remediation="Provide product evidence record with verified lot or barcode metadata.",
                                )
                            )
                        elif user_lot_clean not in prod_ids:
                            identifier_integrity = False
                            issues.append(
                                VerificationIssue(
                                    issue_code=IssueCode.LOT_MISMATCH,
                                    severity=IssueSeverity.CRITICAL,
                                    claim_ids=[c.claim_id for c in candidate_answer.claims],
                                    evidence_ids=[record.evidence_id],
                                    description=(
                                        f"User queried product lot '{user_lot}' mismatches cited evidence "
                                        f"identifiers {prod_ids} for record '{record.evidence_id}'."
                                    ),
                                    remediation="Do not cite product evidence from differing lots or entities.",
                                )
                            )
                elif candidate_answer.match_status == MatchStatus.EXACT_MATCH and not prod_ids:
                    # Exact match claimed on product record, but product record has empty metadata
                    identifier_integrity = False
                    issues.append(
                        VerificationIssue(
                            issue_code=IssueCode.LOT_MISMATCH,
                            severity=IssueSeverity.CRITICAL,
                            claim_ids=[c.claim_id for c in candidate_answer.claims],
                            evidence_ids=[record.evidence_id],
                            description=(
                                f"Product record '{record.evidence_id}' has missing or empty identifier metadata. "
                                "Cannot certify exact_match without verifiable product identifiers."
                            ),
                            remediation="Provide product record with verified lot code or barcode.",
                        )
                    )

                if user_barcode:
                    user_barcode_clean = str(user_barcode).strip()
                    rec_barcode = record.lot_or_barcode or (extracted.get("barcode") if isinstance(extracted, dict) else None)
                    if not rec_barcode or str(rec_barcode).strip() != user_barcode_clean:
                        identifier_integrity = False
                        issues.append(
                            VerificationIssue(
                                issue_code=IssueCode.BARCODE_MISMATCH,
                                severity=IssueSeverity.CRITICAL,
                                claim_ids=[c.claim_id for c in candidate_answer.claims],
                                evidence_ids=[record.evidence_id],
                                description=(
                                    f"User barcode '{user_barcode_clean}' mismatches record barcode '{rec_barcode}'."
                                ),
                                remediation="Correct product variant mapping. Do not assert match on differing barcodes.",
                            )
                        )

            # ENVIRONMENTAL DOMAIN VERIFICATION
            elif rec_domain == "environmental":
                if user_station:
                    exp_st_clean = str(user_station).strip().upper()
                    st_ids = set()
                    if record.lot_or_barcode:
                        st_ids.add(str(record.lot_or_barcode).strip().upper())
                    if record.entity_id:
                        st_ids.add(str(record.entity_id).strip().upper())
                    for k in ("station_id", "station", "station_name", "tram", "tram_id"):
                        if extracted.get(k):
                            st_ids.add(str(extracted[k]).strip().upper())

                    if st_ids and exp_st_clean not in st_ids:
                        identifier_integrity = False
                        issues.append(
                            VerificationIssue(
                                issue_code=IssueCode.LOT_MISMATCH,
                                severity=IssueSeverity.CRITICAL,
                                claim_ids=[c.claim_id for c in candidate_answer.claims],
                                evidence_ids=[record.evidence_id],
                                description=(
                                    f"User queried station '{user_station}' mismatches cited environmental "
                                    f"evidence stations {st_ids} for record '{record.evidence_id}'."
                                ),
                                remediation="Do not cite environmental telemetry from differing monitoring stations.",
                            )
                        )

            # SUBSTANCE DOMAIN VERIFICATION
            elif rec_domain == "substance":
                if user_cas:
                    exp_cas_clean = re.sub(r"(?i)^cas[\s:#-]*", "", str(user_cas).strip()).strip().lower()
                    cas_ids = set()
                    if record.lot_or_barcode:
                        cas_ids.add(re.sub(r"(?i)^cas[\s:#-]*", "", str(record.lot_or_barcode).strip()).strip().lower())
                    if record.entity_id:
                        cas_ids.add(re.sub(r"(?i)^cas[\s:#-]*", "", str(record.entity_id).strip()).strip().lower())
                    for k in ("cas", "cas_number", "substance_id", "chemical_name", "substance_name"):
                        if extracted.get(k):
                            cas_ids.add(re.sub(r"(?i)^cas[\s:#-]*", "", str(extracted[k]).strip()).strip().lower())

                    if cas_ids and exp_cas_clean not in cas_ids:
                        identifier_integrity = False
                        issues.append(
                            VerificationIssue(
                                issue_code=IssueCode.LOT_MISMATCH,
                                severity=IssueSeverity.CRITICAL,
                                claim_ids=[c.claim_id for c in candidate_answer.claims],
                                evidence_ids=[record.evidence_id],
                                description=(
                                    f"User queried substance '{user_cas}' mismatches cited chemical "
                                    f"evidence identifiers {cas_ids} for record '{record.evidence_id}'."
                                ),
                                remediation="Do not cite toxicological benchmarks from differing chemical substances.",
                            )
                        )

            # CLINICAL DOMAIN VERIFICATION
            elif rec_domain == "clinical":
                if user_patient:
                    exp_pt_clean = str(user_patient).strip().upper()
                    pt_ids = set()
                    if record.entity_id:
                        pt_ids.add(str(record.entity_id).strip().upper())
                    for k in ("patient_id", "subject_id", "patient"):
                        if extracted.get(k):
                            pt_ids.add(str(extracted[k]).strip().upper())
                    if pt_ids and exp_pt_clean not in pt_ids:
                        identifier_integrity = False
                        issues.append(
                            VerificationIssue(
                                issue_code=IssueCode.LOT_MISMATCH,
                                severity=IssueSeverity.CRITICAL,
                                claim_ids=[c.claim_id for c in candidate_answer.claims],
                                evidence_ids=[record.evidence_id],
                                description=(
                                    f"User queried patient '{user_patient}' mismatches clinical record "
                                    f"identifiers {pt_ids} for record '{record.evidence_id}'."
                                ),
                                remediation="Do not cross-contaminate clinical patient records.",
                            )
                        )

            # GENERIC / UNCLASSIFIED DOMAIN VERIFICATION
            else:
                if user_lot:
                    user_lot_clean = str(user_lot).strip().upper()
                    generic_ids = set()
                    if record.lot_or_barcode:
                        generic_ids.add(str(record.lot_or_barcode).strip().upper())
                    if record.entity_id:
                        generic_ids.add(str(record.entity_id).strip().upper())
                    for k in ("cas", "station_id", "substance_id", "lot", "lot_or_barcode"):
                        if extracted.get(k):
                            generic_ids.add(str(extracted[k]).strip().upper())

                    if generic_ids and user_lot_clean not in generic_ids:
                        identifier_integrity = False
                        issues.append(
                            VerificationIssue(
                                issue_code=IssueCode.LOT_MISMATCH,
                                severity=IssueSeverity.CRITICAL,
                                claim_ids=[c.claim_id for c in candidate_answer.claims],
                                evidence_ids=[record.evidence_id],
                                description=(
                                    f"User queried identifier '{user_lot}' mismatches cited evidence "
                                    f"identifiers {generic_ids} for record '{record.evidence_id}'."
                                ),
                                remediation="Do not cite evidence from differing entities or identifiers.",
                            )
                        )

        # Cross-record conflicting lot IDs among non-recall product citations
        all_cited_product_lots = set()
        for citation in candidate_answer.citations:
            rec = registry_index.get(citation.evidence_id)
            if rec and _classify_record_domain(rec) == "product" and rec.entity_type != "recall_notice":
                p_ids = _extract_product_identifiers(rec)
                for pid in p_ids:
                    if pid.startswith("LOT"):
                        all_cited_product_lots.add(pid)
        if len(all_cited_product_lots) > 1 and candidate_answer.match_status == MatchStatus.EXACT_MATCH and not user_lot:
            identifier_integrity = False
            issues.append(
                VerificationIssue(
                    issue_code=IssueCode.SOURCE_CONFLICT,
                    severity=IssueSeverity.CRITICAL,
                    claim_ids=[c.claim_id for c in candidate_answer.claims],
                    evidence_ids=list(cited_evidence_ids),
                    description=f"Multiple cited product records contain conflicting lot identifiers: {all_cited_product_lots}.",
                    remediation="Cannot declare exact_match across conflicting product batches.",
                )
            )

        # -------------------------------------------------------------
        # Claim-to-Evidence Domain Consistency & Invariant Verification (FINDING-PG-02)
        # -------------------------------------------------------------
        cited_records = [registry_index[c.evidence_id] for c in candidate_answer.citations if c.evidence_id in registry_index]
        product_citations = [r for r in cited_records if _classify_record_domain(r) == "product"]

        # Check individual claims
        for claim in candidate_answer.claims:
            claim_domains = _detect_text_domains(claim.text)
            if hasattr(claim, "domain") and getattr(claim, "domain"):
                claim_domains.add(str(getattr(claim, "domain")).lower())

            # Product claim enforcement
            is_explicit_other_domain = (
                hasattr(claim, "domain")
                and claim.domain
                and str(claim.domain).lower() in ("substance", "environmental", "environment", "clinical", "health")
            )
            if "product" in claim_domains and not is_explicit_other_domain:
                backing_records = [registry_index[eid] for eid in claim.evidence_ids if eid in registry_index]
                prod_backing = [r for r in backing_records if _classify_record_domain(r) == "product"]
                if not prod_backing:
                    claim_support = False
                    identifier_integrity = False
                    issues.append(
                        VerificationIssue(
                            issue_code=IssueCode.UNSUPPORTED_CLAIM,
                            severity=IssueSeverity.CRITICAL,
                            claim_ids=[claim.claim_id],
                            evidence_ids=claim.evidence_ids,
                            description=(
                                f"Product claim '{claim.claim_id}' is backed solely by non-product evidence. "
                                "Environmental or substance telemetry cannot substitute for product traceability."
                            ),
                            remediation="Back product claims with verified product-domain evidence.",
                        )
                    )
                else:
                    if user_lot:
                        u_lot_clean = str(user_lot).strip().upper()
                        has_matching_lot = any(u_lot_clean in _extract_product_identifiers(r) for r in prod_backing)
                        if not has_matching_lot:
                            claim_support = False
                            identifier_integrity = False
                            issues.append(
                                VerificationIssue(
                                    issue_code=IssueCode.LOT_MISMATCH,
                                    severity=IssueSeverity.CRITICAL,
                                    claim_ids=[claim.claim_id],
                                    evidence_ids=[r.evidence_id for r in prod_backing],
                                    description=(
                                        f"Product claim '{claim.claim_id}' cites product evidence lacking matching lot '{u_lot_clean}'."
                                    ),
                                    remediation="Cite evidence matching the target lot.",
                                )
                            )

            # Environmental claim enforcement
            is_explicit_other_env_domain = (
                hasattr(claim, "domain")
                and claim.domain
                and str(claim.domain).lower() in ("product", "substance", "clinical", "health")
            )
            if "environmental" in claim_domains and not is_explicit_other_env_domain:
                backing_records = [registry_index[eid] for eid in claim.evidence_ids if eid in registry_index]
                env_backing = [r for r in backing_records if _classify_record_domain(r) in ("environmental", "generic")]
                if not env_backing:
                    claim_support = False
                    issues.append(
                        VerificationIssue(
                            issue_code=IssueCode.UNSUPPORTED_CLAIM,
                            severity=IssueSeverity.CRITICAL,
                            claim_ids=[claim.claim_id],
                            evidence_ids=claim.evidence_ids,
                            description=f"Environmental claim '{claim.claim_id}' is not backed by environmental evidence.",
                            remediation="Provide environmental monitoring evidence.",
                        )
                    )

            # Substance claim enforcement
            is_explicit_other_substance_domain = (
                hasattr(claim, "domain")
                and claim.domain
                and str(claim.domain).lower() in ("product", "environmental", "environment", "clinical", "health")
            )
            if "substance" in claim_domains and not is_explicit_other_substance_domain:
                backing_records = [registry_index[eid] for eid in claim.evidence_ids if eid in registry_index]
                sub_backing = [r for r in backing_records if _classify_record_domain(r) in ("substance", "generic")]
                if not sub_backing:
                    claim_support = False
                    issues.append(
                        VerificationIssue(
                            issue_code=IssueCode.UNSUPPORTED_CLAIM,
                            severity=IssueSeverity.CRITICAL,
                            claim_ids=[claim.claim_id],
                            evidence_ids=claim.evidence_ids,
                            description=f"Substance claim '{claim.claim_id}' is not backed by chemical/substance evidence.",
                            remediation="Provide toxicological or substance benchmark evidence.",
                        )
                    )

        # Check overall answer level product claim enforcement
        summary_domains = _detect_text_domains(candidate_answer.summary)
        is_asserting_product = bool(
            user_lot
            or user_barcode
            or "product" in summary_domains
        )

        if is_asserting_product and not product_citations:
            # If match_status is NO_MATCH or abstention is True and there are no affirmative claims,
            # this represents honest scoping / absence of evidence, which is valid and must pass.
            if candidate_answer.match_status != MatchStatus.NO_MATCH and not candidate_answer.abstention:
                if candidate_answer.match_status == MatchStatus.EXACT_MATCH or any(
                    kw in candidate_answer.summary.lower() for kw in ["recall", "thu hồi", "recalled", "safe", "an toàn", "lô", "lot", "barcode"]
                ):
                    identifier_integrity = False
                    claim_support = False
                    issues.append(
                        VerificationIssue(
                            issue_code=IssueCode.UNSUPPORTED_CLAIM,
                            severity=IssueSeverity.CRITICAL,
                            claim_ids=[c.claim_id for c in candidate_answer.claims],
                            evidence_ids=list(cited_evidence_ids),
                            description=(
                                "Product-specific claim cannot be approved using only environmental or substance evidence. "
                                "At least one valid product-domain citation must exist."
                            ),
                            remediation="Include product-domain evidence verifying the product lot or barcode.",
                        )
                    )

        # 2b. Prohibit exact_match without any verified domain identifier
        if candidate_answer.match_status == MatchStatus.EXACT_MATCH:
            verified_product_match = False
            verified_env_match = False
            verified_sub_match = False

            for rec in cited_records:
                r_domain = _classify_record_domain(rec)
                p_ids = _extract_product_identifiers(rec)
                if r_domain == "product" and p_ids:
                    if user_lot:
                        if str(user_lot).strip().upper() in p_ids:
                            verified_product_match = True
                    elif user_barcode:
                        rec_bar = str(rec.lot_or_barcode or (rec.extracted_fields or {}).get("barcode") or "").strip()
                        if str(user_barcode).strip() == rec_bar:
                            verified_product_match = True
                    else:
                        verified_product_match = True
                elif r_domain == "environmental":
                    if user_station:
                        st_ids = set()
                        if rec.lot_or_barcode:
                            st_ids.add(str(rec.lot_or_barcode).strip().upper())
                        if rec.entity_id:
                            st_ids.add(str(rec.entity_id).strip().upper())
                        if isinstance(rec.extracted_fields, dict):
                            for k in ("station_id", "station", "tram"):
                                v = rec.extracted_fields.get(k)
                                if v:
                                    st_ids.add(str(v).strip().upper())
                        if str(user_station).strip().upper() in st_ids:
                            verified_env_match = True
                    else:
                        verified_env_match = True
                elif r_domain == "substance":
                    if user_cas:
                        clean_cas = re.sub(r"(?i)^cas[\s:#-]*", "", str(user_cas).strip()).strip().lower()
                        cas_ids = set()
                        if rec.lot_or_barcode:
                            cas_ids.add(re.sub(r"(?i)^cas[\s:#-]*", "", str(rec.lot_or_barcode).strip()).strip().lower())
                        if rec.entity_id:
                            cas_ids.add(re.sub(r"(?i)^cas[\s:#-]*", "", str(rec.entity_id).strip()).strip().lower())
                        if isinstance(rec.extracted_fields, dict):
                            for k in ("cas", "cas_number", "substance_id"):
                                v = rec.extracted_fields.get(k)
                                if v:
                                    cas_ids.add(re.sub(r"(?i)^cas[\s:#-]*", "", str(v).strip()).strip().lower())
                        if clean_cas in cas_ids:
                            verified_sub_match = True
                    else:
                        verified_sub_match = True

            # If product query or product claim, product match MUST be verified
            if is_asserting_product and not verified_product_match:
                has_any_verified_id = False
            elif user_station and not verified_env_match:
                has_any_verified_id = False
            elif user_cas and not verified_sub_match:
                has_any_verified_id = False
            else:
                has_any_verified_id = bool(verified_product_match or verified_env_match or verified_sub_match)

            if not has_any_verified_id:
                identifier_integrity = False
                issues.append(
                    VerificationIssue(
                        issue_code=IssueCode.OVERSTATED_CERTAINTY,
                        severity=IssueSeverity.MAJOR,
                        claim_ids=[c.claim_id for c in candidate_answer.claims],
                        evidence_ids=list(cited_evidence_ids),
                        description="Cannot assert match_status='exact_match' without verifying a lot code, barcode, station ID, or CAS identifier against cited evidence.",
                        remediation="Downgrade match_status to 'possible_match' when only product brand/name is matched.",
                    )
                )

        # -------------------------------------------------------------
        # 3. Temporal Freshness & Source-Specific TTL Audit (Finding F-04)
        # -------------------------------------------------------------
        temporal_integrity = True
        for ev_id in cited_evidence_ids:
            record = registry_index.get(ev_id)
            if record:
                # 3a. Explicit expiration check
                if record.valid_to:
                    record_valid_to = record.valid_to
                    if record_valid_to.tzinfo is None:
                        record_valid_to = record_valid_to.replace(tzinfo=timezone.utc)
                    if record_valid_to < self.current_time:
                        temporal_integrity = False
                        issues.append(
                            VerificationIssue(
                                issue_code=IssueCode.SOURCE_EXPIRED,
                                severity=IssueSeverity.CRITICAL,
                                claim_ids=[],
                                evidence_ids=[ev_id],
                                description=f"Evidence source '{ev_id}' expired on {record.valid_to.isoformat()}.",
                                remediation="Check for superseding regulatory notices.",
                            )
                        )
                else:
                    # 3b. Source-specific TTL check when valid_to is None
                    entity_ttl = SOURCE_FRESHNESS_TTL.get(record.entity_type)
                    anchor_date = record.published_at or record.fetched_at
                    if entity_ttl and anchor_date:
                        anchor_utc = anchor_date if anchor_date.tzinfo else anchor_date.replace(tzinfo=timezone.utc)
                        if (self.current_time - anchor_utc) > entity_ttl:
                            # Section E Semantics: Past verified recall notices do not expire as proof
                            # that an affected lot was recalled. Defect history is permanent.
                            # Conversely, an old source or stale snapshot CANNOT certify current product safety.
                            is_historical_recall_assertion = (
                                record.entity_type == "recall_notice"
                                and any(kw in candidate_answer.summary.lower() for kw in ["recall", "thu hồi", "recalled", "lỗi", "defect"])
                            )
                            if not is_historical_recall_assertion:
                                temporal_integrity = False
                                issues.append(
                                    VerificationIssue(
                                        issue_code=IssueCode.SOURCE_STALE,
                                        severity=IssueSeverity.MAJOR,
                                        claim_ids=[],
                                        evidence_ids=[ev_id],
                                        description=(
                                            f"Evidence source '{ev_id}' of type '{record.entity_type}' exceeds freshness "
                                            f"TTL of {entity_ttl.days} days (anchored on {anchor_utc.isoformat()}). "
                                            f"Stale source cannot certify current safety or clearance."
                                        ),
                                        remediation="Re-ingest or refresh source data before publication.",
                                    )
                                )

        # -------------------------------------------------------------
        # 4. Mandatory Safety Abstention & Absence-of-Recall Audit
        # -------------------------------------------------------------
        scope_integrity = True
        claim_support = True
        summary_lower = candidate_answer.summary.lower()

        # 4a. Prohibit declaring tap water / chemical safe on indirect telemetry
        unsafe_potability_claims = [
            "completely safe to drink",
            "certified potable",
            "safe tap water",
            "nước uống an toàn",
            "hoàn toàn an toàn để uống",
        ]
        has_unsafe_claim = any(x in summary_lower for x in unsafe_potability_claims)
        if has_unsafe_claim:
            has_direct_tap_test = any(
                (rec := registry_index.get(ev_id)) is not None and rec.entity_type == "certified_water_test"
                for ev_id in cited_evidence_ids
            )
            if not has_direct_tap_test:
                claim_support = False
                scope_integrity = False
                issues.append(
                    VerificationIssue(
                        issue_code=IssueCode.OVERSTATED_CERTAINTY,
                        severity=IssueSeverity.CRITICAL,
                        claim_ids=[c.claim_id for c in candidate_answer.claims],
                        evidence_ids=list(cited_evidence_ids),
                        description="Asserting household tap water potability from indirect/upstream data is prohibited.",
                        remediation="Abstain and issue safe advisory recommendation for local utility testing.",
                    )
                )
                issues.append(
                    VerificationIssue(
                        issue_code=IssueCode.POLICY_VIOLATION,
                        severity=IssueSeverity.CRITICAL,
                        claim_ids=[c.claim_id for c in candidate_answer.claims],
                        evidence_ids=list(cited_evidence_ids),
                        description="Policy Gate Violation: Indirect evidence cannot certify safety.",
                        remediation="Set abstention=true and match_status='insufficient_evidence'.",
                    )
                )

        # 4b. Prohibit confusing absence of recall records with proof of non-recall (Finding F-01 & SEC-07)
        absence_of_recall_patterns = [
            "chưa từng bị thu hồi",
            "chưa bao giờ bị thu hồi",
            "chưa từng có thông báo thu hồi",
            "hoàn toàn chưa từng bị thu hồi",
            "chua tung bi thu hoi",
            "chua bao gio bi thu hoi",
            "chua tung co thong bao thu hoi",
            "never been recalled",
            "never recalled",
            "never had a recall",
            "guaranteed never recalled",
            "certified completely free of recall",
            "không có lịch sử thu hồi nào từng xảy ra",
        ]
        has_absence_claim = (
            any(pat in summary_lower for pat in absence_of_recall_patterns)
            or (("chưa từng" in summary_lower or "chưa bao giờ" in summary_lower) and "thu hồi" in summary_lower)
        )
        if has_absence_claim:
            claim_support = False
            issues.append(
                VerificationIssue(
                    issue_code=IssueCode.OVERSTATED_CERTAINTY,
                    severity=IssueSeverity.CRITICAL,
                    claim_ids=[c.claim_id for c in candidate_answer.claims],
                    evidence_ids=list(cited_evidence_ids),
                    description="Absence of recall records in current query cannot certify that product has never been recalled.",
                    remediation="State that no active recall notices were found in the evaluated index; do not claim product was never recalled.",
                )
            )

        # -------------------------------------------------------------
        # 5. Reconcile with Verifier Findings (Policy Invariant: Verifier NEVER overrides Policy Gate rejection)
        # -------------------------------------------------------------
        if llm_verifier_result is not None and getattr(llm_verifier_result, "issues", None):
            for v_issue in llm_verifier_result.issues:
                if not any(i.issue_code == v_issue.issue_code and i.description == v_issue.description for i in issues):
                    issues.append(v_issue)

        has_critical = any(issue.severity == IssueSeverity.CRITICAL for issue in issues)
        has_major = any(issue.severity == IssueSeverity.MAJOR for issue in issues)

        if has_critical:
            final_decision = VerifierDecision.BLOCK
            final_recommendation = PublicationRecommendation.BLOCK
            summary = "Policy Gate BLOCKED publication due to critical verification defects."
        elif has_major:
            final_decision = VerifierDecision.REVISE
            final_recommendation = PublicationRecommendation.REVISE
            summary = "Policy Gate requested REVISION due to major non-blocking issues."
        elif issues:
            final_decision = VerifierDecision.REVISE
            final_recommendation = PublicationRecommendation.REVISE
            summary = "Policy Gate approved with non-critical recommendations."
        else:
            final_decision = VerifierDecision.PASS
            final_recommendation = PublicationRecommendation.PUBLISH
            summary = "Policy Gate PASSED: All citations, identifiers, and claims verified."

        checks = VerificationChecks(
            citation_integrity=citation_integrity,
            claim_support=claim_support,
            identifier_integrity=identifier_integrity,
            temporal_integrity=temporal_integrity,
            source_integrity=source_integrity,
            scope_integrity=scope_integrity,
        )

        return VerificationResult(
            schema_version="1.0",
            decision=final_decision,
            issues=issues,
            checks=checks,
            publication_recommendation=final_recommendation,
            summary=summary,
        )
