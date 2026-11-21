"""Adversarial and Regression Hardening Test Suite for Phase 9J.

Covers 10 core integrity dimensions:
1. Verified record metadata mutation (lot_or_barcode, entity_type, entity_id) blocked in InMemoryEvidenceRepository.
2. Verified record metadata mutation blocked in PostgresEvidenceRepository.
3. PostgreSQL SQL trigger blocks direct SQL UPDATE on metadata or extracted_fields of verified records.
4. Semantic retrieval evaluator fail-closed behavior with require_populated_corpus=True.
5. Semantic retrieval CLI execution against empty corpus.
6. Persistent audit ledger verification delegation and detection of backend storage corruption.
7. Release Gate --strict mode returning exit code 2 on CONDITIONAL decisions.
8. Release Gate default mode returning exit code 0 on CONDITIONAL decisions.
9. Release Gate stages catching unexpected exceptions gracefully as FAIL without crashing.
10. Packaging data auditor provenance status classification (declared real vs physical assets on disk).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import uuid
from unittest.mock import patch

import pytest

from packages.audit.privacy_logger import PrivacyAuditLogger
from packages.audit.storage_backend import InMemoryAuditBackend, JsonlAuditBackend
from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.retrieval_eval import (
    RetrievalBenchmarkManifest,
    RetrievalQueryAnnotation,
)
from scripts.onboard_packaging_data import PackagingDataAuditor
from scripts.release_gate import (
    StageResult,
    main as release_gate_main,
    run_stage_physical_ocr_dataset,
    run_stage_pytest_suite,
    run_stage_security_ssrf,
)
from services.retrieval.evaluator import SemanticRetrievalEvaluator
from services.retrieval.repository_contract import (
    EvidenceOverwriteError,
    InMemoryEvidenceRepository,
    PostgresEvidenceRepository,
    get_test_database_url,
)
from services.retrieval.semantic_retrieval import SemanticRetrievalService


# ==============================================================================
# FIXTURES
# ==============================================================================

@pytest.fixture
def in_memory_repo():
    return InMemoryEvidenceRepository()


@pytest.fixture
def postgres_repo():
    db_url = get_test_database_url()
    if not db_url:
        pytest.skip("TERRA_TEST_DB_URL is not set.")
    repo = PostgresEvidenceRepository(db_url=db_url)
    repo.init_schema()
    return repo


def cleanup_postgres_record(repo: PostgresEvidenceRepository, evidence_id: str):
    """Safely delete test records by temporarily disabling the protect trigger."""
    with repo._get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DROP TRIGGER IF EXISTS trg_protect_verified_evidence ON evidence_records;")
            cur.execute("DELETE FROM evidence_records WHERE evidence_id = %s;", (evidence_id,))
            cur.execute("""
                CREATE TRIGGER trg_protect_verified_evidence
                BEFORE UPDATE OR DELETE ON evidence_records
                FOR EACH ROW
                EXECUTE FUNCTION protect_verified_evidence();
            """)
        conn.commit()


# ==============================================================================
# TEST 1 & 2: METADATA MUTATION BLOCKING ON VERIFIED RECORDS
# ==============================================================================

def test_in_memory_verified_metadata_mutation_blocked(in_memory_repo):
    """Verify that altering lot_or_barcode, entity_type, or entity_id on a VERIFIED record raises EvidenceOverwriteError."""
    ev_id = f"EVID-MEM-{uuid.uuid4().hex[:8]}"
    base_record = EvidenceRecord(
        evidence_id=ev_id,
        source_id="supplier_cert",
        publisher="National Lab",
        entity_type="product",
        entity_id="PROD-001",
        lot_or_barcode="LOT-2026-X",
        raw_artifact_hash="a" * 64,
        review_status=ReviewStatus.VERIFIED,
        extracted_fields={"purity": "99.8%"},
    )
    in_memory_repo.save(base_record)

    # Attempt to change lot_or_barcode
    mutated_lot = base_record.model_copy(update={"lot_or_barcode": "LOT-TAMPERED-99"})
    with pytest.raises(EvidenceOverwriteError, match=r"Cannot alter metadata.*of verified evidence record"):
        in_memory_repo.save(mutated_lot)

    # Attempt to change entity_type
    mutated_type = base_record.model_copy(update={"entity_type": "batch"})
    with pytest.raises(EvidenceOverwriteError, match=r"Cannot alter metadata.*of verified evidence record"):
        in_memory_repo.save(mutated_type)

    # Attempt to change entity_id
    mutated_eid = base_record.model_copy(update={"entity_id": "PROD-HIJACKED"})
    with pytest.raises(EvidenceOverwriteError, match=r"Cannot alter metadata.*of verified evidence record"):
        in_memory_repo.save(mutated_eid)

    # Idempotent re-save of exact same verified record MUST succeed
    in_memory_repo.save(base_record)


def test_postgres_verified_metadata_mutation_blocked(postgres_repo):
    """Verify PostgresEvidenceRepository enforces metadata immutability on VERIFIED records."""
    ev_id = f"EVID-PG-{uuid.uuid4().hex[:8]}"
    base_record = EvidenceRecord(
        evidence_id=ev_id,
        source_id="regulatory_doc",
        publisher="Ministry Health",
        entity_type="device",
        entity_id="DEV-500",
        lot_or_barcode="LOT-REG-2026",
        raw_artifact_hash="b" * 64,
        review_status=ReviewStatus.VERIFIED,
        extracted_fields={"safety": "grade_a"},
    )
    try:
        postgres_repo.save(base_record)

        # Mutate lot_or_barcode
        tampered_lot = base_record.model_copy(update={"lot_or_barcode": "LOT-FORGED-01"})
        with pytest.raises(EvidenceOverwriteError, match=r"Cannot alter metadata.*of verified evidence record"):
            postgres_repo.save(tampered_lot)

        # Mutate entity_id
        tampered_eid = base_record.model_copy(update={"entity_id": "DEV-SWAPPED"})
        with pytest.raises(EvidenceOverwriteError, match=r"Cannot alter metadata.*of verified evidence record"):
            postgres_repo.save(tampered_eid)

        # Exact re-save MUST succeed idempotently
        postgres_repo.save(base_record)
    finally:
        cleanup_postgres_record(postgres_repo, ev_id)


# ==============================================================================
# TEST 3: DATABASE TRIGGER BLOCKS DIRECT SQL UPDATES ON VERIFIED RECORDS
# ==============================================================================

def test_postgres_sql_trigger_blocks_metadata_update(postgres_repo):
    """Verify that PostgreSQL trigger protect_verified_evidence aborts direct SQL UPDATE on metadata or extracted_fields."""
    ev_id = f"EVID-TRG-{uuid.uuid4().hex[:8]}"
    base_record = EvidenceRecord(
        evidence_id=ev_id,
        source_id="customs_manifest",
        publisher="Customs Auth",
        entity_type="manifest",
        entity_id="CUST-888",
        lot_or_barcode="LOT-CUSTOMS-ORIGINAL",
        raw_artifact_hash="c" * 64,
        review_status=ReviewStatus.VERIFIED,
        extracted_fields={"declared_value": 150000},
    )
    try:
        postgres_repo.save(base_record)

        with postgres_repo._get_connection() as conn:
            with conn.cursor() as cur:
                # 1. Attempt raw SQL update on lot_or_barcode
                with pytest.raises(Exception) as exc_lot:
                    cur.execute(
                        "UPDATE evidence_records SET lot_or_barcode = 'LOT-MALICIOUS' WHERE evidence_id = %s;",
                        (ev_id,),
                    )
                assert "verified evidence record" in str(exc_lot.value)
            conn.rollback()

            with conn.cursor() as cur:
                # 2. Attempt raw SQL update on extracted_fields
                with pytest.raises(Exception) as exc_fields:
                    cur.execute(
                        "UPDATE evidence_records SET extracted_fields = '{\"declared_value\": 10}'::jsonb WHERE evidence_id = %s;",
                        (ev_id,),
                    )
                assert "verified evidence record" in str(exc_fields.value)
            conn.rollback()

            with conn.cursor() as cur:
                # 3. Attempt raw SQL update on entity_id
                with pytest.raises(Exception) as exc_eid:
                    cur.execute(
                        "UPDATE evidence_records SET entity_id = 'CUST-COMPROMISED' WHERE evidence_id = %s;",
                        (ev_id,),
                    )
                assert "verified evidence record" in str(exc_eid.value)
            conn.rollback()
    finally:
        cleanup_postgres_record(postgres_repo, ev_id)


# ==============================================================================
# TEST 4 & 5: SEMANTIC RETRIEVAL EVALUATOR & EMPTY CORPUS HARDENING
# ==============================================================================

def test_semantic_retrieval_evaluator_require_populated_corpus():
    """Verify evaluator returns NO_CORPUS and blocks when corpus is empty and require_populated_corpus=True."""
    empty_repo = InMemoryEvidenceRepository()
    service = SemanticRetrievalService(repository=empty_repo)
    evaluator = SemanticRetrievalEvaluator(service=service)

    # Benchmark manifest with an approved query
    manifest = RetrievalBenchmarkManifest(
        dataset_version="1.0",
        description="Test Retrieval Benchmark",
        queries=[
            RetrievalQueryAnnotation(
                query_id="Q-01",
                query_text="Tìm kiếm thuốc hạ sốt",
                relevant_document_ids=["PROD-FEVER-01"],
                review_status="approved",
                approved_by="Lead Pharmacist Auditor",
            )
        ],
    )

    # Evaluation on empty corpus with require_populated_corpus=True
    report = evaluator.evaluate_manifest(
        manifest=manifest,
        require_populated_corpus=True,
    )

    assert report.is_blocked is True
    assert report.evaluation_state == "NO_CORPUS"
    assert "empty (0 records)" in report.block_reason
    assert report.total_queries == 1
    assert report.evaluated_queries == 0


def test_semantic_retrieval_evaluator_empty_manifest_blocks():
    """Verify evaluator blocks on empty query set in manifest."""
    repo = InMemoryEvidenceRepository()
    repo.save(EvidenceRecord(
        evidence_id="EVID-1",
        source_id="test",
        publisher="test",
        entity_type="test",
        raw_artifact_hash="d" * 64,
        review_status=ReviewStatus.REVIEWED,
    ))
    service = SemanticRetrievalService(repository=repo)
    evaluator = SemanticRetrievalEvaluator(service=service)

    empty_manifest = RetrievalBenchmarkManifest(
        dataset_version="1.0",
        description="Empty",
        queries=[],
    )

    report = evaluator.evaluate_manifest(manifest=empty_manifest, require_populated_corpus=True)
    assert report.is_blocked is True
    assert report.evaluation_state == "NO_GROUND_TRUTH"


# ==============================================================================
# TEST 6: AUDIT LEDGER BACKEND INTEGRITY VERIFICATION
# ==============================================================================

def test_audit_logger_verify_chain_integrity_with_corrupted_backend(tmp_path):
    """Verify PrivacyAuditLogger.verify_chain_integrity() detects tampering in persistent backend storage."""
    jsonl_file = tmp_path / "audit_backend.jsonl"
    backend = JsonlAuditBackend(file_path=jsonl_file)
    logger = PrivacyAuditLogger(backend=backend)

    # Record 3 events
    for i in range(1, 4):
        logger.record_event(
            request_id=f"req-{i}",
            component="integrity_test",
            raw_text=f"Integrity check event {i}",
        )

    # Initial chain verification must pass
    assert logger.verify_chain_integrity() is True

    # Re-instantiate logger with same backend to simulate reload
    reloaded_logger = PrivacyAuditLogger(backend=backend)
    reloaded_logger.reload_from_storage()
    assert reloaded_logger.verify_chain_integrity() is True

    # Tamper with the raw JSONL file on disk (alter component of 2nd event)
    lines = jsonl_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 3
    event_2 = json.loads(lines[1])
    event_2["component"] = "tampered_component"
    lines[1] = json.dumps(event_2)
    jsonl_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Re-check integrity on logger; verify_chain_integrity() MUST detect corruption via backend check
    assert logger.verify_chain_integrity() is False


# ==============================================================================
# TEST 7 & 8: RELEASE GATE STRICT VS DEFAULT EXIT CODE CONTRACTS
# ==============================================================================

def test_release_gate_default_mode_conditional_exit_code_0():
    """In default mode, CONDITIONAL decisions (due to Stage 6 NO_IMAGES) return exit code 0."""
    mock_pytest_res = StageResult(7, "Pytest Test Suite", "PASS", "398 passed", 15.0)
    with patch("scripts.release_gate.run_stage_pytest_suite", return_value=mock_pytest_res):
        with patch.dict(os.environ, {"TERRA_RELEASE_STRICT": "0"}):
            exit_code = release_gate_main([])
            assert exit_code == 0


def test_release_gate_strict_mode_conditional_exit_code_2():
    """In --strict mode or TERRA_RELEASE_STRICT=1, CONDITIONAL decisions return exit code 2."""
    mock_pytest_res = StageResult(7, "Pytest Test Suite", "PASS", "398 passed", 15.0)
    with patch("scripts.release_gate.run_stage_pytest_suite", return_value=mock_pytest_res):
        # 1. Via CLI flag --strict
        exit_code_cli = release_gate_main(["--strict"])
        assert exit_code_cli == 2

        # 2. Via environment variable TERRA_RELEASE_STRICT=1
        with patch.dict(os.environ, {"TERRA_RELEASE_STRICT": "1"}):
            exit_code_env = release_gate_main([])
            assert exit_code_env == 2


# ==============================================================================
# TEST 9: RELEASE GATE CATCHES STAGE EXCEPTIONS GRACEFULLY AS FAIL
# ==============================================================================

def test_release_gate_catches_stage_exception_as_fail():
    """Verify that unexpected exceptions in release gate stages are caught and produce FAIL without crashing."""
    with patch("services.vision.ocr_harness.PhysicalOCREvaluationHarness.evaluate_directory", side_effect=RuntimeError("Hardware fault")):
        res = run_stage_physical_ocr_dataset()
        assert res.stage_id == 6
        assert res.status == "FAIL"
        assert "Hardware fault" in res.details


def test_release_gate_pytest_zero_passed_fails():
    """Verify Stage 7 fails if pytest reports zero passing tests."""
    with patch("subprocess.run") as mock_sub:
        mock_sub.return_value.returncode = 0
        mock_sub.return_value.stdout = "============================= 0 passed in 0.05s ============================="
        mock_sub.return_value.stderr = ""
        res = run_stage_pytest_suite()
        assert res.stage_id == 7
        assert res.status == "FAIL"
        assert "Zero passing tests" in res.details


# ==============================================================================
# TEST 10: PACKAGING DATA AUDITOR PROVENANCE STATUS CLASSIFICATION
# ==============================================================================

def test_packaging_auditor_provenance_status_classification(tmp_path):
    """Verify PackagingDataAuditor accurately assigns dataset_provenance_status."""
    # 1. Manifest declared as real (is_synthetic=False) but 0 physical images on disk
    manifest_data = {
        "dataset_version": "1.0",
        "description": "Real Packaging Dataset",
        "is_synthetic": False,
        "samples": [
            {
                "image_file": "sample_01.jpg",
                "ground_truth_text": "Sample 01 Text",
                "category": "carton",
                "quality_status": "benchmark_ready",
            }
        ]
    }
    manifest_file = tmp_path / "manifest.json"
    manifest_file.write_text(json.dumps(manifest_data), encoding="utf-8")

    auditor = PackagingDataAuditor(tmp_path)
    report = auditor.run_inventory()
    assert report["dataset_provenance_status"] == "DECLARED_AS_REAL_BUT_ZERO_PHYSICAL_ASSETS"

    # 2. Manifest marked as synthetic
    manifest_data["is_synthetic"] = True
    manifest_file.write_text(json.dumps(manifest_data), encoding="utf-8")
    report_syn = auditor.run_inventory()
    assert report_syn["dataset_provenance_status"] == "SYNTHETIC"
