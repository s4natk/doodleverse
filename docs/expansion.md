# Seventeen-category experiment

The expanded model and app run locally. The production site still uses `gap-1ce366c1a170`, the original six-category model. The [original model card](model-card.md) and [release measurements](benchmark-results.md) remain the baseline.

## Dataset and model

[The v2 manifest](../ml/splits/v2.json) records the ordered labels, sample indices, source row counts, and SHA-256 of each Google Quick, Draw! bitmap file. It reuses the original six classes' partitions in order, then samples the new classes deterministically. The 68,000 byte-distinct drawings comprise 47,600 train, 10,200 validation, and 10,200 test examples. Each label contributes 2,800, 600, and 600 respectively. The frozen v1 manifest, score marker, and weights are preserved. [Quick, Draw! dataset](https://github.com/googlecreativelab/quickdraw-dataset)

The existing CNN uses three convolution blocks with batch normalization and ReLU, two max-pooling stages, global average pooling, dropout, and a softmax sized from the ordered labels. Training compares 32/64/128 and 16/32/64 filters on the same split and seed. It selects the kept model on validation macro-F1 and uses warm latency to break close ties. The input remains 28×28 float32 with ink in `[0, 1]`. A separate probe measures how the service rasterizer performs on Quick, Draw! strokes before the frozen bitmap test split is scored.

The rejection gate compares the maximum softmax score and its margin over the runner-up. Validation controls the thresholds. The app leaves ambiguous predictions in the correction panel until the person chooses. The gate can still accept unfamiliar drawings with high confidence because classification is limited to the known labels.

## Measured results

Both models use the wide CNN. The six-category run used the original seed 1729 and retained epoch 14 after 18 epochs. The expanded run trained locally on CPU with seed 1729, batch size 128, Adam starting at 0.001, early-stopping patience 4, and the original training-only translation and dropout. It retained epoch 19 of 20. The retained model scores 90.1% on training and 88.5% on validation. Train and validation macro-F1 are 0.902 and 0.885. The v2 logistic baseline scores 64.77% on validation (macro-F1 0.6413). The narrow CNN scores 84.63% (macro-F1 0.8435), so the validation rule picks the wide CNN by 0.0417 macro-F1. All v2 class splits are balanced.

| Metric | Original six-category model | Expanded 17-category model |
| --- | ---: | ---: |
| Train / validation / test drawings | 16,800 / 3,600 / 3,600 | 47,600 / 10,200 / 10,200 |
| Test accuracy | 95.03% | 88.82% |
| Test macro-F1 | 95.02% | 88.88% |
| Coverage (accepted) | 86.83% | 59.12% |
| Rejection rate | 13.17% | 40.88% |
| Accuracy among accepted predictions | 99.14% | 99.29% |
| Traced CPU p50 / p95 | 0.660 / 0.734 ms | 0.663 / 0.754 ms |
| Eager CPU p50 / p95 | 6.016 / 6.915 ms | 5.999 / 6.859 ms |
| Parameters | 94,118 | 95,537 |
| Keras export bytes | 433,944 | 439,621 |

Latency uses 300 interleaved batch-of-one calls per export, cycling the same 48 validation bitmaps after 20 warm-ups. The machine is a Ryzen 9 7945HX under Windows 11 with TensorFlow 2.21.0 and Keras 3.15.1. Traced latency measures the model forward path used by the server. Rasterization, HTTP, and browser rendering are outside those timings.

On the identical original 3,600 test rows, the 17-category model retained all 17 outputs. It scored **86.69% accuracy**, **91.63% macro-F1 over six truth classes**, **53.14% coverage**, and **99.01% accepted accuracy**. Predictions into any of the 11 new labels count as errors for this slice. For the 17-category test rows and subset, see the frozen [v2 score marker](../ml/splits/v2.test-scored.json) and the local sidecar.

### Per-category test scores

All rows have 600 expanded test drawings. The original F1 column uses the six-category test results.

| Category | Original F1 | Expanded precision | Expanded recall | Expanded F1 |
| --- | ---: | ---: | ---: | ---: |
| sun | 0.973 | 0.975 | 0.923 | 0.949 |
| cloud | 0.952 | 0.789 | 0.785 | 0.787 |
| tree | 0.939 | 0.916 | 0.903 | 0.909 |
| flower | 0.944 | 0.896 | 0.948 | 0.921 |
| car | 0.962 | 0.914 | 0.848 | 0.880 |
| cat | 0.931 | 0.828 | 0.793 | 0.810 |
| star | — | 0.958 | 0.942 | 0.950 |
| moon | — | 0.912 | 0.933 | 0.923 |
| rainbow | — | 0.990 | 0.968 | 0.979 |
| bush | — | 0.679 | 0.737 | 0.707 |
| bus | — | 0.881 | 0.950 | 0.914 |
| bicycle | — | 0.960 | 0.960 | 0.960 |
| dog | — | 0.733 | 0.738 | 0.736 |
| bird | — | 0.804 | 0.818 | 0.811 |
| fish | — | 0.949 | 0.923 | 0.936 |
| house | — | 0.978 | 0.982 | 0.980 |
| mountain | — | 0.969 | 0.947 | 0.958 |

The largest swap was cloud/bush (103 clouds called bush and 93 bushes called cloud). Cat/dog contributed 76 and 56 errors, and car/bus contributed 54 and 15. Car and bicycle were swapped in 7 cases. Sun and star were swapped in 13 cases, sun and moon in 6, and star and moon in 2. Tree and bush were swapped in 25 cases, and bird and fish in 19. These are counts from the untouched expanded bitmap test.

### Uncertainty and rasterization

The selected validation-only threshold is a 0.90 margin with a 0.00 score floor. It accepted 59.23% of validation and got 99.35% of those predictions right. On test it accepted 6,030 and got 5,987 right. The original gate used a 0.70 margin and accepted a higher fraction of its test set.

| Validation minimum margin | Coverage | Accepted accuracy |
| ---: | ---: | ---: |
| 0.60 | 78.52% | 97.12% |
| 0.70 | 74.06% | 98.05% |
| 0.90 | 59.23% | 99.35% |
| 0.95 | 50.94% | 99.62% |

The raw scores have 0.0201 validation and 0.0223 test expected calibration error. Temperature scaling fit on one 5,100-example validation half reduced ECE on the other half from 0.0194 to 0.0136 and NLL from 0.3702 to 0.3697. The exported model uses raw softmax scores and the thresholds selected for those scores.

The synthetic probe rejected 55 of 64 out-of-vocabulary drawings with the new model and 42 of 64 with the original. The expanded model still accepted five boxes as house. The probe covered lines, boxes, crosshatches, and scribbles. It illustrates closed-vocabulary failures on simple shapes.

On 8,500 Quick, Draw! stroke pairs, bitmap accuracy was 88.80% and the existing stroke rasterizer scored 88.64%. On the check half, the current raster scored 89.53% and the best setting chosen on the other half scored 89.65%. The small difference supported keeping the same 12-pixel stroke width and 0.08 padding.

## Local verification and release

Chromium replayed independent cached strokes into the actual loopback frontend and FastAPI server. It recognized and placed one selected drawing per category and left a close call in the correction panel. The same expanded client worked with the backed-up six-category model. This was a functional smoke test with selected examples. The split metrics above measure recognition accuracy.

126 Python tests, 98 Vitest tests, and 9 Playwright tests passed. Ruff, ESLint, and TypeScript checks passed. Playwright covered the mobile correction grid, the rendered eleven new entities, shared traffic, and world cleanup. The real smoke also checked model identity and CORS, and verified that the expanded server rejects a stale client's undeclared label contract.

The release is `gap-7d70dfea2c45`, with model SHA-256 `7d70dfea2c45f28b74c933957fa462e2c2e3ba3087ab89047c935a663b6d26be`. The scored sidecar SHA-256 is `4d6af3477cedf77f2640b388157a5eb931a3d0302a140aaf4aba9657f2da8a44`. The scored sidecar records the export provenance. A future approved upload uses `models/gap-7d70dfea2c45/`. Both release files must match to reuse that prefix.

The expanded API, model, and frontend were verified locally. Docker Compose configuration passed validation. The unavailable Docker daemon prevented a container build on this machine.

## Repeat the experiment

Install Python 3.12 dependencies with `python -m pip install --constraint requirements.lock -e ".[dev]"`. From the repository root, run:

```bash
python -m doodleverse.data.prepare
python -m doodleverse.training.train_baseline
python -m doodleverse.training.compare --reuse-baseline
python -m doodleverse.training.select_cnn
python -m doodleverse.training.analyze
python -m doodleverse.training.skew --per-class 500
python -m doodleverse.training.export
python -m doodleverse.training.score_test_split
python -m doodleverse.training.model_card
python -m bench.compare_models --expanded-dir artifacts/v2
python infra/aws/deploy.py --plan --model-dir artifacts/v2/model
```

The test scorer allows one pass per manifest path and freezes a marker before publishing its metrics. For an independent reproduction, copy `ml/splits/v2.json` to an ignored run directory without changing its bytes and pass that path with `--manifest` to each training and evaluation command. Pass a fresh `--artifact-dir` for the run and `--out-dir <artifact-dir>/baseline` to `train_baseline`. The original scored v2 files and the v1 artifacts can then stay in place. The default output is `artifacts/v2/`, including its `model/`, `figures/`, MLflow store, and generated model card.

Use [the local run commands](../README.md#run-it) to verify the app and [the deployment runbook](deploy.md#stage-the-17-category-release) for the future frontend-first rollout and rollback.

The comparison writes `artifacts/v2/model-benchmark.json`. The figures in `artifacts/v2/figures/` include `cnn_learning_curves.png`, `test_confusion.png`, and `gate_coverage.png`. The actual browser smoke replay is in the local `artifacts/v2/smoke/` folder. Run `python artifacts/v2/smoke/candidates.py` to refresh excluded-split stroke candidates, then `node artifacts/v2/smoke/run.mjs` on Windows to repeat the real browser test.
