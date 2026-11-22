"""Class-balanced splits with stable indices across dataset revisions."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

from doodleverse.classes import LABELS, LEGACY_LABELS
from doodleverse.data.download import BITMAP_URL, bitmap_path

SEED = 1729
SAMPLES_PER_CLASS = 4000
TRAIN_FRACTION = 0.70
VAL_FRACTION = 0.15
SPLIT_NAMES = ("train", "val", "test")


def make_manifest(
    class_counts: dict[str, int],
    seed: int = SEED,
    samples_per_class: int = SAMPLES_PER_CLASS,
    *,
    labels: tuple[str, ...] = LABELS,
) -> dict:
    """Same seed and class counts always return the same indices."""

    missing = [label for label in labels if label not in class_counts]
    if missing:
        raise ValueError(f"Missing class counts for {missing}.")
    if samples_per_class < 10:
        raise ValueError("samples_per_class must be at least 10 so every split is non-empty.")

    rng = np.random.default_rng(seed)
    n_train = int(samples_per_class * TRAIN_FRACTION)
    n_val = int(samples_per_class * VAL_FRACTION)
    n_test = samples_per_class - n_train - n_val
    if n_train < 1 or n_val < 1 or n_test < 1:
        raise ValueError("Split fractions produced an empty split.")

    splits: dict[str, list[dict[str, int | str]]] = {name: [] for name in SPLIT_NAMES}
    for label in labels:
        count = int(class_counts[label])
        if count < samples_per_class:
            raise ValueError(
                f"{label} has {count} drawings, which is fewer than {samples_per_class}."
            )
        chosen = rng.choice(count, size=samples_per_class, replace=False)
        rng.shuffle(chosen)
        grouped = {
            "train": chosen[:n_train],
            "val": chosen[n_train : n_train + n_val],
            "test": chosen[n_train + n_val :],
        }
        for split_name, indices in grouped.items():
            for index in indices.tolist():
                splits[split_name].append({"label": label, "index": int(index)})

    return {
        "seed": int(seed),
        "samples_per_class": int(samples_per_class),
        "labels": list(labels),
        "fractions": {
            "train": n_train / samples_per_class,
            "val": n_val / samples_per_class,
            "test": n_test / samples_per_class,
        },
        "splits": splits,
    }


def expand_manifest(raw_dir: Path, legacy: dict, seed: int = SEED) -> dict:
    """Append balanced, distinct bitmaps without changing an original row or split."""

    counts = assert_manifest_integrity(legacy)
    if tuple(legacy["labels"]) != LEGACY_LABELS:
        raise ValueError("The base manifest must contain the original six labels in order.")
    splits = {name: list(legacy["splits"][name]) for name in SPLIT_NAMES}
    sizes = {name: counts[name][LEGACY_LABELS[0]] for name in SPLIT_NAMES}
    selected_count = sum(sizes.values())
    seen: set[bytes] = set()
    source_files = {}
    rng = np.random.default_rng(seed)

    for label in LABELS:
        path = bitmap_path(raw_dir, label)
        images = np.load(path, mmap_mode="r", allow_pickle=False)
        if images.ndim != 2 or images.shape[1] != 784 or images.dtype != np.uint8:
            raise ValueError(f"{path} must be a uint8 array of 784-pixel rows.")
        with path.open("rb") as handle:
            source_files[label] = {"rows": len(images), "sha256": hashlib.file_digest(handle, "sha256").hexdigest()}

        if label in LEGACY_LABELS:
            for split in SPLIT_NAMES:
                for row in legacy["splits"][split]:
                    if row["label"] != label:
                        continue
                    index = row["index"]
                    if index >= len(images):
                        raise ValueError(f"The frozen {label} index {index} is outside {path}.")
                    fingerprint = hashlib.sha256(images[index]).digest()
                    if fingerprint in seen:
                        raise ValueError(f"The frozen split contains a duplicate bitmap at {label}/{index}.")
                    seen.add(fingerprint)
            continue

        chosen = []
        for index in rng.permutation(len(images)):
            fingerprint = hashlib.sha256(images[index]).digest()
            if fingerprint in seen:
                continue
            seen.add(fingerprint)
            chosen.append(int(index))
            if len(chosen) == selected_count:
                break
        if len(chosen) != selected_count:
            raise ValueError(f"{label} does not contain {selected_count} distinct drawings.")

        start = 0
        for split in SPLIT_NAMES:
            end = start + sizes[split]
            splits[split].extend({"label": label, "index": index} for index in chosen[start:end])
            start = end

    return {
        "version": "v2",
        "source": {"bitmap_url": BITMAP_URL, "files": source_files},
        "seed": int(seed),
        "samples_per_class": selected_count,
        "labels": list(LABELS),
        "fractions": dict(legacy["fractions"]),
        "splits": splits,
    }


def assert_manifest_integrity(manifest: dict) -> dict[str, dict[str, int]]:
    """Raise if any (label, index) pair is reused or a class is unbalanced."""

    labels = tuple(manifest["labels"])
    if labels not in (LEGACY_LABELS, LABELS):
        raise AssertionError("Manifest label order does not match a supported model contract.")
    seen: set[tuple[str, int]] = set()
    counts: dict[str, dict[str, int]] = {
        split: {label: 0 for label in labels} for split in SPLIT_NAMES
    }
    if set(manifest["splits"]) != set(SPLIT_NAMES):
        raise AssertionError("Manifest is missing a split.")
    for split_name in SPLIT_NAMES:
        for row in manifest["splits"][split_name]:
            label, index = row["label"], row["index"]
            if type(index) is not int or index < 0:
                raise AssertionError(f"Invalid index {index!r} for {label}.")
            key = (label, index)
            if key in seen:
                raise AssertionError(f"Duplicate example {key} leaked across splits.")
            seen.add(key)
            if key[0] not in counts[split_name]:
                raise AssertionError(f"Unexpected label {key[0]}.")
            counts[split_name][key[0]] += 1
    for split_name, by_label in counts.items():
        totals = set(by_label.values())
        if len(totals) != 1 or 0 in totals:
            raise AssertionError(f"{split_name} is not class-balanced: {by_label}")
    if sum(counts[split][labels[0]] for split in SPLIT_NAMES) != manifest["samples_per_class"]:
        raise AssertionError("Observed draws per class do not match the manifest.")
    return counts


def write_manifest(manifest: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest), encoding="utf-8")


def read_manifest(path: Path) -> dict:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    assert_manifest_integrity(manifest)
    return manifest
