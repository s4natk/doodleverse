"""Compare frozen exports using their recorded test scores and the same local CPU inputs."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

from bench.machine import git_state, machine, versions, write_results
from doodleverse.classes import LABELS, LEGACY_LABELS
from doodleverse.data.load import load_split
from doodleverse.data.splits import read_manifest
from doodleverse.gate import accept, top_two
from doodleverse.preprocess.strokes import strokes_to_model_input
from doodleverse.training import DEFAULT_ARTIFACT_DIR, DEFAULT_MANIFEST
from doodleverse.training.export import MODEL_FILE, SIDECAR_FILE, sha256
from doodleverse.training.select_cnn import interleaved_latency
from doodleverse_api.predictor import Predictor

PAIR_GROUPS = (
    ("cat", "dog"),
    ("car", "bus", "bicycle"),
    ("sun", "star", "moon"),
    ("tree", "bush"),
    ("bird", "fish"),
)


def read_export(artifact_dir: Path, labels: tuple[str, ...]) -> tuple[Path, dict]:
    source = artifact_dir / "model"
    path = source / MODEL_FILE
    sidecar = json.loads((source / SIDECAR_FILE).read_text(encoding="utf-8"))
    if tuple(sidecar["labels"]) != labels or sidecar["sha256"] != sha256(path):
        raise ValueError(f"The export in {source} does not match its labels or SHA-256.")
    if sidecar["test"] is None:
        raise ValueError(f"The export in {source} has not been scored on the test split.")
    return path, sidecar


def out_of_distribution_inputs(seed: int = 1729) -> dict[str, np.ndarray]:
    """Four synthetic stroke families for a confidence sanity check, not validation or test data."""
    rng = np.random.default_rng(seed)
    sketches = {name: [] for name in ("line", "box", "crosshatch", "scribble")}
    for _ in range(16):
        x0, y0 = rng.integers(20, 90, size=2).tolist()
        x1, y1 = rng.integers(160, 240, size=2).tolist()
        sketches["line"].append([[(x0, y0), (x1, y1)]])
        sketches["box"].append([[(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]])
        sketches["crosshatch"].append([[(x0, y0), (x1, y1)], [(x0, y1), (x1, y0)]])
        points = rng.integers(20, 240, size=(16, 2)).tolist()
        sketches["scribble"].append([[(x, y) for x, y in points]])
    return {
        name: np.concatenate([strokes_to_model_input(strokes, 256, 256) for strokes in examples])
        for name, examples in sketches.items()
    }


def out_of_distribution_stats(model, sidecar: dict, sketches: dict[str, np.ndarray]) -> dict:
    results = {}
    for name, inputs in sketches.items():
        probs = np.asarray(model(inputs, training=False))
        predicted, confidence, margin = top_two(probs)
        gate = sidecar["gate"]
        kept = accept(probs, gate["min_score"], gate["min_margin"])
        names = [sidecar["labels"][index] for index in predicted[kept]]
        results[name] = {
            "count": len(inputs),
            "rejected": int((~kept).sum()),
            "accepted_labels": {label: names.count(label) for label in sorted(set(names))},
            "mean_confidence": float(confidence.mean()),
            "mean_margin": float(margin.mean()),
            "mean_entropy_nats": float(-(probs * np.log(np.maximum(probs, 1e-12))).sum(axis=1).mean()),
        }
    return results


def traced_latency(predictors: dict[str, Predictor], inputs: np.ndarray, warmups: int = 20, calls: int = 300) -> dict:
    """Time the traced forward pass used by the API, with batch size one."""
    batches = inputs[:, None, :, :, None]
    samples: dict[str, list[float]] = {name: [] for name in predictors}
    for index in range(warmups + calls):
        batch = batches[index % len(batches)]
        for name, predictor in predictors.items():
            start = time.perf_counter_ns()
            predictor.probabilities(batch)
            if index >= warmups:
                samples[name].append((time.perf_counter_ns() - start) / 1_000_000)
    return {
        name: {"p50_ms": float(np.percentile(times, 50)), "p95_ms": float(np.percentile(times, 95))}
        for name, times in samples.items()
    }


def compare_models(legacy_dir: Path, expanded_dir: Path, manifest: Path, raw_dir: Path) -> dict:
    import tensorflow as tf

    entries = {
        "original_six": read_export(legacy_dir, LEGACY_LABELS),
        "expanded": read_export(expanded_dir, LABELS),
    }
    expanded = read_manifest(manifest)
    legacy = read_manifest(Path("ml/splits/v1.json"))
    if entries["expanded"][1]["split"]["manifest_sha256"] != sha256(manifest):
        raise ValueError("The scored expanded export uses a different dataset manifest.")
    if [row for row in expanded["splits"]["test"] if row["label"] in LEGACY_LABELS] != legacy["splits"]["test"]:
        raise ValueError("The expanded test split does not preserve the original six test rows.")
    images, targets = load_split(expanded, "val", raw_dir)
    timing_inputs = images[np.concatenate([np.flatnonzero(targets == n)[:8] for n in range(len(LEGACY_LABELS))])]
    sketches = out_of_distribution_inputs()
    with tf.device("/CPU:0"):
        models = {name: tf.keras.models.load_model(path, compile=False) for name, (path, _) in entries.items()}
        latency = interleaved_latency(models, timing_inputs)
        serving = traced_latency({name: Predictor(path.parent) for name, (path, _) in entries.items()}, timing_inputs)
        ood = {
            name: out_of_distribution_stats(models[name], sidecar, sketches)
            for name, (_, sidecar) in entries.items()
        }
    results = {}
    for name, artifact_dir, split in (("original_six", legacy_dir, legacy), ("expanded", expanded_dir, expanded)):
        path, sidecar = entries[name]
        report = json.loads(
            (artifact_dir / f"cnn-{sidecar['variant']}" / "metrics.json").read_text(encoding="utf-8")
        )
        results[name] = {
            "model_version": sidecar.get("model_version", f"{sidecar['variant']}-{sidecar['sha256'][:12]}"),
            "sha256": sidecar["sha256"],
            "categories": len(sidecar["labels"]),
            "bytes": path.stat().st_size,
            "parameters": sidecar["parameter_count"],
            "dataset": {partition: len(rows) for partition, rows in split["splits"].items()},
            "training": {key: value for key, value in report.items() if key not in {"confusion_matrix", "per_class"}},
            "gate": sidecar["gate"],
            "test": sidecar["test"],
            "cpu_ms": latency[name],
            "traced_cpu_ms": serving[name],
            "synthetic_ood": ood[name],
        }
    matrix = results["expanded"]["test"]["confusion_matrix"]
    index = {label: number for number, label in enumerate(LABELS)}
    return {
        "machine": machine(),
        "versions": versions("tensorflow", "tensorflow-cpu", "keras", "numpy"),
        "git": git_state(),
        "timing": {"inputs": len(timing_inputs), "warmups": 20, "calls_per_model": 300, "device": "CPU"},
        **results,
        "similar_category_confusions": {
            f"{true} → {predicted}": matrix[index[true]][index[predicted]]
            for group in PAIR_GROUPS
            for true in group
            for predicted in group
            if true != predicted
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--legacy-dir", type=Path, default=Path("artifacts"))
    parser.add_argument("--expanded-dir", type=Path, default=DEFAULT_ARTIFACT_DIR)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = compare_models(args.legacy_dir, args.expanded_dir, args.manifest, args.raw_dir)
    destination = args.out or args.expanded_dir / "model-benchmark.json"
    write_results(destination, result)
    print(f"wrote {destination}")


if __name__ == "__main__":
    main()
