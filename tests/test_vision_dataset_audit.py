"""Tests for Phase A Computer Vision Dataset Auditor (`training.vision.dataset_audit`)."""

from __future__ import annotations

import json
from pathlib import Path
from PIL import Image

from scripts.audit_vision_dataset import main as audit_cli_main
from training.vision.dataset_audit import VisionDatasetAuditor


def _write_rgb_png(path: Path, size=(240, 320), color=(30, 120, 200)) -> None:
    img = Image.new("RGB", size, color=color)
    img.save(path, format="PNG")


def test_audit_detects_unlabeled_flat_directory(tmp_path: Path):
    _write_rgb_png(tmp_path / "img1.png", color=(20, 40, 80))
    _write_rgb_png(tmp_path / "img2.png", size=(320, 240), color=(210, 50, 30))

    auditor = VisionDatasetAuditor()
    report = auditor.audit_directory(tmp_path, repo_root=tmp_path)

    assert report.summary.exists is True
    assert report.summary.total_valid_images == 2
    assert report.summary.corrupted_count == 0
    assert report.summary.has_ground_truth_labels is False
    assert report.summary.has_class_directory_structure is False
    assert report.summary.supervised_training_ready is False
    assert any("unlabeled" in issue.lower() for issue in report.summary.blocking_issues)


def test_audit_detects_corrupted_images_and_exact_duplicates(tmp_path: Path):
    cls_a = tmp_path / "class_a"
    cls_b = tmp_path / "class_b"
    cls_a.mkdir()
    cls_b.mkdir()

    img_a = cls_a / "a1.png"
    _write_rgb_png(img_a, color=(90, 110, 130))
    # Exact duplicate across folders
    (cls_b / "b_dup.png").write_bytes(img_a.read_bytes())
    # Corrupted JPEG payload
    (cls_b / "corrupt.jpg").write_bytes(b"\xff\xd8\xff\xe0CORRUPTED_BYTES")

    auditor = VisionDatasetAuditor()
    report = auditor.audit_directory(tmp_path, repo_root=tmp_path)

    assert report.summary.total_files == 3
    assert report.summary.total_valid_images == 2
    assert report.summary.corrupted_count == 1
    assert report.summary.corrupted_files[0]["file"] == "class_b/corrupt.jpg"
    assert len(report.summary.exact_duplicate_groups) == 1
    assert len(report.summary.near_duplicate_pairs) >= 1
    assert report.summary.supervised_training_ready is False


def test_audit_recognizes_labeled_class_directories_when_clean(tmp_path: Path):
    (tmp_path / "carton").mkdir()
    (tmp_path / "bottle").mkdir()
    _write_rgb_png(tmp_path / "carton" / "c1.png", color=(10, 200, 10))
    _write_rgb_png(tmp_path / "bottle" / "b1.png", color=(200, 10, 200))

    auditor = VisionDatasetAuditor()
    report = auditor.audit_directory(tmp_path, repo_root=tmp_path)

    assert report.summary.has_class_directory_structure is True
    assert report.summary.supervised_training_ready is True
    assert report.summary.orientation_counts == {"portrait": 2}


def test_audit_cli_generates_json_and_md_without_mutating_dataset(tmp_path: Path):
    ds = tmp_path / "raw_photos"
    ds.mkdir()
    p1 = ds / "sample.png"
    _write_rgb_png(p1, color=(55, 66, 77))
    original_bytes = p1.read_bytes()

    json_out = tmp_path / "out" / "audit.json"
    md_out = tmp_path / "out" / "audit.md"
    rc = audit_cli_main(["--dataset-dir", str(ds), "--json-out", str(json_out), "--md-out", str(md_out)])

    assert rc == 0
    assert json_out.is_file()
    assert md_out.is_file()
    data = json.loads(json_out.read_text(encoding="utf-8"))
    assert data["summary"]["total_valid_images"] == 1
    assert p1.read_bytes() == original_bytes
