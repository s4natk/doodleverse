from __future__ import annotations

import argparse
from pathlib import Path

from doodleverse.classes import LABELS, LEGACY_LABELS
from doodleverse.data.download import bitmap_row_count, download_bitmaps
from doodleverse.data.splits import (
    SAMPLES_PER_CLASS,
    SEED,
    assert_manifest_integrity,
    expand_manifest,
    make_manifest,
    read_manifest,
    write_manifest,
)

LEGACY_MANIFEST = Path("ml/splits/v1.json")
EXPANDED_MANIFEST = Path("ml/splits/v2.json")


def prepare(
    raw_dir: Path,
    manifest_path: Path,
    seed: int = SEED,
    samples_per_class: int = SAMPLES_PER_CLASS,
    skip_download: bool = False,
    *,
    legacy_manifest_path: Path = LEGACY_MANIFEST,
    version: str = "v2",
) -> dict:
    if version not in {"v1", "v2"}:
        raise ValueError(f"Unsupported dataset version {version!r}.")
    labels = LEGACY_LABELS if version == "v1" else LABELS
    legacy = read_manifest(legacy_manifest_path) if version == "v2" else None
    original_paths = {legacy_manifest_path.resolve(), LEGACY_MANIFEST.resolve()}
    if legacy is not None and manifest_path.resolve() in original_paths:
        raise ValueError("The expanded split cannot overwrite the frozen v1 manifest.")
    if legacy is not None and samples_per_class != legacy["samples_per_class"]:
        raise ValueError(
            f"The expanded split must match the frozen split's {legacy['samples_per_class']} drawings per class."
        )

    if not skip_download:
        download_bitmaps(raw_dir, labels)
    if legacy is None:
        counts = {label: bitmap_row_count(raw_dir / f"{label}.npy") for label in labels}
        manifest = make_manifest(counts, seed=seed, samples_per_class=samples_per_class, labels=labels)
    else:
        manifest = expand_manifest(raw_dir, legacy, seed)
    assert_manifest_integrity(manifest)
    if manifest_path.exists():
        if read_manifest(manifest_path) != manifest:
            raise ValueError(f"Refusing to replace the existing split at {manifest_path}; choose a new manifest path.")
    else:
        write_manifest(manifest, manifest_path)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Download Quick, Draw! bitmaps and write splits.")
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--version", choices=("v1", "v2"), default="v2")
    parser.add_argument("--manifest", type=Path, help="Output path (defaults to ml/splits/<version>.json).")
    parser.add_argument("--legacy-manifest", type=Path, default=LEGACY_MANIFEST)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--samples", type=int, default=SAMPLES_PER_CLASS)
    parser.add_argument("--skip-download", action="store_true")
    args = parser.parse_args()
    manifest_path = args.manifest or (LEGACY_MANIFEST if args.version == "v1" else EXPANDED_MANIFEST)
    manifest = prepare(
        raw_dir=args.raw_dir,
        manifest_path=manifest_path,
        seed=args.seed,
        samples_per_class=args.samples,
        skip_download=args.skip_download,
        legacy_manifest_path=args.legacy_manifest,
        version=args.version,
    )
    print(
        f"Verified {manifest_path} with {len(manifest['labels'])} classes, "
        f"{manifest['samples_per_class']} drawings per class, seed {manifest['seed']}."
    )


if __name__ == "__main__":
    main()
