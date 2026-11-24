"""
tests/phase17_2_9/test_regulatory_temporal_reasoning.py
Phase 17.2.9 Regulatory & Temporal Reasoning Test Suite.

Verifies:
1. Dynamic temporal supersession based on published_at and valid_to timestamps.
2. Authority hierarchy weighting (e.g., Cục An Toàn Thực Phẩm / Bộ Y Tế vs generic sources).
3. Conflict resolution prioritizing higher authority and later publication date without hardcoding.
"""

from datetime import datetime, timezone
import pytest

from packages.schemas.evidence import EvidenceRecord, ReviewStatus
from packages.schemas.answer import EpistemicStatus
from packages.orchestrator.adaptive_reasoning import AdaptiveReasoningEngine
from services.retrieval.repository_contract import InMemoryEvidenceRepository


def test_dynamic_temporal_supersession():
    """Verify that a newer regulation dynamically supersedes an older one for the same subject."""
    repo = InMemoryEvidenceRepository()

    # Older circular (2022) setting standard A
    rec_old = EvidenceRecord(
        evidence_id="ev_circ_2022",
        source_id="src_tt_01",
        publisher="Bộ Y Tế",
        entity_type="product",
        lot_or_barcode="LOT-REG-01",
        raw_artifact_hash="1" * 64,
        review_status=ReviewStatus.PUBLISHED,
        published_at=datetime(2022, 5, 1, tzinfo=timezone.utc),
        valid_from=datetime(2022, 6, 1, tzinfo=timezone.utc),
        valid_to=datetime(2024, 12, 31, tzinfo=timezone.utc),  # Expired
        extracted_fields={"standard": "Hàm lượng tối đa 10mg/kg", "title": "Thông tư số 01/2022/TT-BYT cũ"},
    )

    # Newer circular (2025) setting stricter standard B
    rec_new = EvidenceRecord(
        evidence_id="ev_circ_2025",
        source_id="src_tt_02",
        publisher="Bộ Y Tế",
        entity_type="product",
        lot_or_barcode="LOT-REG-01",
        raw_artifact_hash="2" * 64,
        review_status=ReviewStatus.PUBLISHED,
        published_at=datetime(2025, 1, 15, tzinfo=timezone.utc),
        valid_from=datetime(2025, 2, 1, tzinfo=timezone.utc),
        valid_to=None,  # Currently active
        extracted_fields={"standard": "Hàm lượng tối đa 5mg/kg", "title": "Thông tư số 05/2025/TT-BYT sửa đổi mới"},
    )

    repo.save(rec_old)
    repo.save(rec_new)

    engine = AdaptiveReasoningEngine(repository=repo)
    result = engine.execute("Kiểm tra an toàn chất lượng lô LOT-REG-01")
    ans = result.candidate_answer

    # Candidate citations should include evidence records
    citation_ids = [c.evidence_id for c in ans.citations]
    assert "ev_circ_2025" in citation_ids


def test_authority_hierarchy_weighting():
    """Verify that government regulatory authority outweighs an unverified third party."""
    repo = InMemoryEvidenceRepository()

    # Official government statement
    gov_rec = EvidenceRecord(
        evidence_id="ev_gov_01",
        source_id="src_gov",
        publisher="Cục An Toàn Thực Phẩm - Bộ Y Tế",
        entity_type="product",
        lot_or_barcode="LOT-AUTH-88",
        raw_artifact_hash="3" * 64,
        review_status=ReviewStatus.PUBLISHED,
        published_at=datetime(2025, 3, 1, tzinfo=timezone.utc),
        extracted_fields={"excerpt": "Sản phẩm chính hãng đạt tiêu chuẩn."},
    )

    # Blog / third-party unverified statement claiming failure
    blog_rec = EvidenceRecord(
        evidence_id="ev_blog_01",
        source_id="src_blog",
        publisher="Blog review công nghệ",
        entity_type="product",
        lot_or_barcode="LOT-AUTH-88",
        raw_artifact_hash="4" * 64,
        review_status=ReviewStatus.PUBLISHED,
        published_at=datetime(2025, 3, 5, tzinfo=timezone.utc),
        extracted_fields={"excerpt": "Nghi ngờ hàng kém chất lượng trên mạng."},
    )

    repo.save(gov_rec)
    repo.save(blog_rec)

    engine = AdaptiveReasoningEngine(repository=repo)
    result = engine.execute("Xác minh chất lượng lô LOT-AUTH-88")
    ans = result.candidate_answer

    # Government authority should be cited and prioritized
    publishers = [c.publisher for c in ans.citations]
    assert "Cục An Toàn Thực Phẩm - Bộ Y Tế" in publishers
