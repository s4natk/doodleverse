"""Softmax label order. Don't reorder this after training."""

from __future__ import annotations

LABELS: tuple[str, ...] = (
    "sun", "cloud", "tree", "flower", "car", "cat",
    "star", "moon", "rainbow", "bush", "bus", "bicycle", "dog", "bird", "fish", "house", "mountain",
)
LEGACY_LABELS = LABELS[:6]
LABEL_TO_INDEX: dict[str, int] = {label: index for index, label in enumerate(LABELS)}
