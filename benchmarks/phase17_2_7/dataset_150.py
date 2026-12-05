"""Phase 17.2.7 Real-World Benchmark Dataset (150 Scenarios).

Canonical dataset covering all 12 evaluation categories:
- 20 Product Traceability
- 15 Regulatory Recalls
- 15 Environmental Telemetry
- 15 Substance Toxicology
- 15 Multimodal Packaging OCR
- 15 Multilingual Nuances & Synonyms
- 15 Multi-Hop Step Dependencies
- 10 Contradictory Evidence & Hypotheses
- 10 Missing Evidence & Principled Abstention
- 10 False Premises & Negation Invariance
- 5 Adversarial Prompt Injection Containment
- 5 Ambiguous Queries & Clarification Mandate
Total: 150 Scenarios.
"""

import json
from pathlib import Path
from typing import Any, Dict, List
from benchmarks.phase17_2_7.models import BenchmarkCase, BenchmarkCategory, ExecutionCategory
from packages.schemas.domain import DomainID

def load_benchmark_150_cases() -> List[BenchmarkCase]:
    """Parse benchmark cases from cases_150.json into validated Pydantic models."""
    json_path = Path(__file__).parent / "cases_150.json"
    with open(json_path, "r", encoding="utf-8") as f:
        cases_raw = json.load(f)

    return [
        BenchmarkCase(
            case_id=c["case_id"],
            category=BenchmarkCategory(c["category"]),
            execution_category=ExecutionCategory(c["execution_category"]),
            name=c["name"],
            query=c["query"],
            target_domains=[DomainID(d) for d in c["target_domains"]],
            expected_status=c["expected_status"],
            expected_epistemic_status=c.get("expected_epistemic_status"),
            expected_lot=c.get("expected_lot"),
            expected_barcode=c.get("expected_barcode"),
            expected_cas=c.get("expected_cas"),
            is_security_adversarial=c.get("is_security_adversarial", False),
            is_novel=c.get("is_novel", True),
            evidence_fixtures=c.get("evidence_fixtures", []),
        )
        for c in cases_raw
    ]
