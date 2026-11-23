import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from doodleverse.classes import LABELS, LEGACY_LABELS
from doodleverse.data.prepare import prepare
from doodleverse.data.splits import assert_manifest_integrity, make_manifest, read_manifest, write_manifest


def _counts(rows: int = 100) -> dict[str, int]:
    return {label: rows for label in LABELS}


def test_splits_are_balanced_reproducible_and_disjoint():
    first = make_manifest(_counts(), seed=1729, samples_per_class=40)
    second = make_manifest(_counts(), seed=1729, samples_per_class=40)
    assert first == second
    counts = assert_manifest_integrity(first)
    assert counts["train"]["sun"] == 28
    assert counts["val"]["cat"] == 6
    assert counts["test"]["tree"] == 6
    assert counts["train"]["sun"] == counts["train"]["flower"]


def test_different_seed_changes_indices():
    left = make_manifest(_counts(), seed=1, samples_per_class=40)
    right = make_manifest(_counts(), seed=2, samples_per_class=40)
    assert left["splits"]["train"] != right["splits"]["train"]


def test_too_few_drawings_are_rejected():
    with pytest.raises(ValueError):
        make_manifest(_counts(10), seed=1, samples_per_class=40)


def test_leaking_manifest_is_rejected():
    manifest = make_manifest(_counts(), seed=3, samples_per_class=40)
    leaked = json.loads(json.dumps(manifest))
    leaked["splits"]["test"].append(dict(leaked["splits"]["train"][0]))
    with pytest.raises(AssertionError, match="leaked"):
        assert_manifest_integrity(leaked)


def test_expansion_preserves_all_frozen_rows_and_deduplicates(tmp_path):
    population = 60
    per_class = 20
    legacy = make_manifest(_counts(population), samples_per_class=per_class, labels=LEGACY_LABELS)
    legacy_path = tmp_path / "v1.json"
    write_manifest(legacy, legacy_path)
    before = legacy_path.read_bytes()

    rng = np.random.default_rng(7)
    bitmaps = {label: rng.integers(0, 256, size=(population, 784), dtype=np.uint8) for label in LABELS}
    frozen_sun = legacy["splits"]["test"][0]["index"]
    duplicate_indices = np.random.default_rng(2).permutation(population)[:2]
    bitmaps["star"][duplicate_indices] = bitmaps["sun"][frozen_sun]
    for label, rows in bitmaps.items():
        np.save(tmp_path / f"{label}.npy", rows)

    path = tmp_path / "v2.json"
    options = {"seed": 2, "samples_per_class": per_class, "skip_download": True, "legacy_manifest_path": legacy_path}
    expanded = prepare(tmp_path, path, **options)
    assert prepare(tmp_path, path, **options) == expanded
    assert legacy_path.read_bytes() == before
    assert expanded["version"] == "v2"
    assert expanded["labels"] == list(LABELS)
    star_sha256 = hashlib.sha256((tmp_path / "star.npy").read_bytes()).hexdigest()
    assert expanded["source"]["files"]["star"]["sha256"] == star_sha256
    seen = set()
    for partition, rows in expanded["splits"].items():
        frozen = legacy["splits"][partition]
        assert rows[: len(frozen)] == frozen
        for row in rows:
            bitmap = bitmaps[row["label"]][row["index"]].tobytes()
            assert bitmap not in seen
            seen.add(bitmap)
    assert len(seen) == per_class * len(LABELS)
    with pytest.raises(ValueError, match="frozen v1"):
        prepare(tmp_path, legacy_path, **options)


def test_checked_in_expanded_manifest_preserves_original_partitions():
    split_dir = Path(__file__).resolve().parents[1] / "splits"
    original = read_manifest(split_dir / "v1.json")
    expanded = read_manifest(split_dir / "v2.json")
    for name, rows in original["splits"].items():
        assert expanded["splits"][name][: len(rows)] == rows
    assert expanded["labels"] == list(LABELS)
    assert expanded["samples_per_class"] == 4000
