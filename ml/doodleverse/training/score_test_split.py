"""Score the test split once with the exported model. A guard file next to the manifest refuses a second run."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from sklearn.metrics import confusion_matrix

from doodleverse.classes import LEGACY_LABELS
from doodleverse.data.load import load_split
from doodleverse.data.splits import read_manifest
from doodleverse.report import upsert_section
from doodleverse.tracking import log_run
from doodleverse.training import DEFAULT_ARTIFACT_DIR, DEFAULT_MANIFEST, DEFAULT_TRACKING_DIR
from doodleverse.training.export import MODEL_FILE, SIDECAR_FILE, sha256
from doodleverse.training.gate import calibration_error, gate_stats
from doodleverse.training.metrics import classification_scores
from doodleverse.training.plots import save_confusion


def guard_path(manifest_path: Path) -> Path:
    return manifest_path.with_name(f"{manifest_path.stem}.test-scored.json")


def refuse_if_scored(manifest_path: Path) -> None:
    guard = guard_path(manifest_path)
    if guard.exists():
        record = json.loads(guard.read_text(encoding="utf-8"))
        raise RuntimeError(
            f"The test split of {manifest_path.name} was already scored, for model {record['model_sha256'][:12]} "
            f"({guard.as_posix()}). It is scored once."
        )


def scored_section(test: dict, sidecar: dict, guard: Path) -> str:
    validation = sidecar["validation"]
    weakest = min(test["per_class"], key=lambda row: row["recall"])
    lines = [
        "## Test split",
        "",
        f"Scored {test['count']:,} drawings after freezing the model, gate, and rasterizer. "
        f"`{guard.as_posix()}` records this run.",
        "",
        "| split | accuracy | macro-F1 | gate coverage | accepted accuracy |",
        "| --- | --- | --- | --- | --- |",
        f"| validation | {validation['accuracy']:.3f} | {validation['macro_f1']:.3f} | "
        f"{validation['gate_coverage']:.1%} | {validation['gate_accepted_accuracy']:.3f} |",
        f"| test | {test['accuracy']:.3f} | {test['macro_f1']:.3f} | {test['gate_coverage']:.1%} | "
        f"{test['gate_accepted_accuracy']:.3f} |",
        "",
        "| class | precision | recall | f1 | support |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in test["per_class"]:
        lines.append(
            f"| {row['label']} | {row['precision']:.3f} | {row['recall']:.3f} | {row['f1']:.3f} | {row['support']} |"
        )
    lines.extend(
        [
            "",
            f"Weakest class on test: {weakest['label']} (recall {weakest['recall']:.3f}). The gate thresholds were "
            "chosen on validation, so the test row is the honest estimate of what they keep.",
            "",
            "[Test confusion](figures/test_confusion.png)",
        ]
    )
    return "\n".join(lines) + "\n"


def test_metrics(probs: np.ndarray, targets: np.ndarray, labels: tuple[str, ...], gate: dict) -> dict:
    predicted = probs.argmax(axis=1)
    scores = classification_scores(targets, predicted, labels)
    stats = gate_stats(probs, targets, gate["min_score"], gate["min_margin"])
    return {
        "count": int(len(targets)),
        **scores,
        "gate_coverage": stats["coverage"],
        "gate_accepted_accuracy": stats["accepted_accuracy"],
        "gate_errors_accepted": stats["errors_accepted"],
        "mean_score": float(probs.max(axis=1).mean()),
        "calibration_error": calibration_error(probs, targets),
    }


def score_test_once(
    manifest_path: Path,
    raw_dir: Path,
    model_dir: Path,
    experiments_path: Path,
    figure_dir: Path,
    tracking_uri: Path | None = None,
) -> dict:
    import tensorflow as tf

    refuse_if_scored(manifest_path)
    sidecar_path = model_dir / SIDECAR_FILE
    sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
    if sha256(model_dir / MODEL_FILE) != sidecar["sha256"]:
        raise RuntimeError(f"{model_dir / MODEL_FILE} does not match the SHA-256 in its sidecar.")
    manifest = read_manifest(manifest_path)
    labels = tuple(manifest["labels"])
    manifest_digest = sha256(manifest_path)
    if tuple(sidecar["labels"]) != labels or sidecar.get("split", {}).get(
        "manifest_sha256", manifest_digest
    ) != manifest_digest:
        raise ValueError("The exported model labels or dataset do not match the test manifest.")
    x_test, y_test = load_split(manifest, "test", raw_dir, allow_test=True)
    model = tf.keras.models.load_model(model_dir / MODEL_FILE, compile=False)
    probs = model.predict(x_test[..., None], batch_size=256, verbose=0)
    if probs.shape != (len(y_test), len(labels)):
        raise ValueError("The model output count does not match the test manifest.")
    predicted = probs.argmax(axis=1)
    matrix = confusion_matrix(y_test, predicted, labels=list(range(len(labels))))
    test = {**test_metrics(probs, y_test, labels, sidecar["gate"]), "confusion_matrix": matrix.tolist()}
    if labels != LEGACY_LABELS:
        legacy_rows = y_test < len(LEGACY_LABELS)
        test["original_six"] = test_metrics(probs[legacy_rows], y_test[legacy_rows], LEGACY_LABELS, sidecar["gate"])
    guard = guard_path(manifest_path)
    record = {
        "manifest": manifest_path.name,
        "manifest_sha256": manifest_digest,
        "model_sha256": sidecar["sha256"],
        "variant": sidecar["variant"],
        "count": test["count"],
        "accuracy": test["accuracy"],
        "macro_f1": test["macro_f1"],
        "gate_coverage": test["gate_coverage"],
        "gate_accepted_accuracy": test["gate_accepted_accuracy"],
    }
    with guard.open("x", encoding="utf-8") as handle:
        handle.write(json.dumps(record, indent=2) + "\n")
    sidecar["test"] = test
    sidecar_path.write_text(json.dumps(sidecar, indent=2), encoding="utf-8")
    save_confusion(matrix, list(labels), figure_dir / "test_confusion.png", "CNN test, scored once")
    upsert_section(experiments_path, "Test split", scored_section(test, sidecar, guard), after="Export")
    if tracking_uri is not None:
        log_run(
            tracking_uri,
            "doodleverse-test",
            "test-once",
            {"variant": sidecar["variant"], "model_sha256": sidecar["sha256"]},
            {key: test[key] for key in ("accuracy", "macro_f1", "gate_coverage", "gate_accepted_accuracy")},
            [sidecar_path],
        )
    return test


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Score the test split once with the exported model.")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--artifact-dir", type=Path, default=DEFAULT_ARTIFACT_DIR)
    parser.add_argument("--model-dir", type=Path)
    parser.add_argument("--experiments", type=Path)
    parser.add_argument("--figure-dir", type=Path)
    parser.add_argument("--tracking-uri", type=Path, default=DEFAULT_TRACKING_DIR)
    args = parser.parse_args()
    test = score_test_once(
        args.manifest,
        args.raw_dir,
        args.model_dir or args.artifact_dir / "model",
        args.experiments or args.artifact_dir / "experiments.md",
        args.figure_dir or args.artifact_dir / "figures",
        args.tracking_uri,
    )
    print(
        f"test accuracy {test['accuracy']:.3f}  macro-F1 {test['macro_f1']:.3f}  "
        f"gate coverage {test['gate_coverage']:.3f}  accepted accuracy {test['gate_accepted_accuracy']:.3f}"
    )


if __name__ == "__main__":
    main()
