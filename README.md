# Doodleverse

Draw it. Bring it to life.

Draw a sun, cloud, tree, flower, car, cat, star, moon, rainbow, bush, bus, bicycle, dog, bird, fish, house, or mountain. A CNN trained on Quick, Draw! names it. Once you confirm, it joins a small animated world with rain, moving animals, and vehicles that share a road.

The live site still serves the six-category release from AWS. The 17-category release runs locally using the instructions below. [Live site](https://doodleverse-alpha.vercel.app) · [Deployment and rollback](docs/deploy.md)

![A car being recognized over a world with a sun, rain, blooming flowers, trees, and a cat](docs/figures/app.png)

Sketches are named with a model trained on the [Quick, Draw!](https://github.com/googlecreativelab/quickdraw-dataset) dataset by Google Creative Lab, used under [CC BY 4.0](NOTICE).

## How it works

The browser sends strokes, not pixels. A FastAPI service rasterizes them with the same 28×28 contract the model was trained on, runs the TensorFlow CNN, and returns the class, its score, the top three, the model version, and an uncertainty flag. A confident answer is confirmed with one tap. An uncertain one is never chosen for you. The world, PixiJS with Matter.js for the cars, runs in the browser. [Architecture](docs/architecture.md).

## Results for the six-category release

- Test split, scored once after the model, the gate, and the rasterizer were frozen: 0.950 accuracy and 0.950 macro-F1 over 3,600 drawings. Logistic regression on the same pixels reached 0.831 validation macro-F1.
- The uncertainty gate answers 86.8% of test drawings without asking, and 0.991 of those answers are right.
- On 3,000 held-back drawings, strokes through this project's rasterizer score 0.947, against 0.949 for Google's own bitmaps of the same strokes.
- Warm `/predict`: 3.89 ms p50 on a local server, 26.69 ms p50 to the deployed API from the same laptop.
- 165 fps with 24 entities in headed Chromium, with the main thread 11.0% busy.

More in the [six-category model card](docs/model-card.md), [original experiments](docs/experiments.md), [service and browser benchmarks](docs/benchmark-results.md), and [API](docs/api.md). See the [17-category experiment](docs/expansion.md) for the local model, held-out comparison, and reproduction commands.

## Limitations

- The recognition vocabulary is closed. The model can still be confident about a drawing outside its classes.
- The model learned from Google's renders of the drawings. The rasterizer gap was measured on Google's simplified strokes, not on live pointer input.
- One training run, one seed, one split. Scores are softmax outputs, not calibrated probabilities.
- Latency and frame rate come from one laptop (Ryzen 9 7945HX, RTX 4080 Laptop GPU) and will differ elsewhere.

## Run it

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python -m doodleverse.data.prepare         # reuse cached bitmaps and prepare ml/splits/v2.json
python -m doodleverse.training.compare     # train the baseline and the CNN
python -m doodleverse.training.select_cnn  # train the narrow CNN and select by validation
python -m doodleverse.training.analyze     # validation mistakes and the uncertainty gate
python -m doodleverse.training.skew        # evaluate the bitmap-to-stroke gap
python -m doodleverse.training.export      # export the model and sidecar in artifacts/v2/model
DOODLEVERSE_MODEL_DIR=artifacts/v2/model uvicorn doodleverse_api.main:app --port 8000
pytest
```

```bash
cd apps/web
npm ci
npm run dev                  # talks to the API on :8000; NEXT_PUBLIC_MOCK_INFERENCE=1 fakes it instead
npm test && npm run lint
npx playwright install chromium
npm run e2e                  # draw / recognize / confirm / rain / reset against a mocked /predict
```

In PowerShell, set `$env:DOODLEVERSE_MODEL_DIR = 'artifacts/v2/model'` before starting `uvicorn`. The API can also load the original model from `artifacts/model`.

To start both apps in Docker after exporting the expanded model:

```bash
DOODLEVERSE_COMPOSE_MODEL_DIR=../artifacts/v2/model docker compose -f infra/docker-compose.yml up --build
```

Benchmarks write JSON to [bench/results](bench/results), with the machine and versions next to the numbers:

```bash
python -m bench.api --container   # model load, warm /predict p50 and p95, container memory and image size
cd apps/web && npm run bench      # frame rate in headed Chromium, empty and with 24 entities
python -m bench.report            # docs/benchmark-results.md
```

The AWS and Vercel deploy is [infra/aws](infra/aws), with the runbook in [docs/deploy.md](docs/deploy.md).

[CI](.github/workflows/ci.yml) runs ruff, pytest, the typecheck, ESLint, Vitest, Playwright against a mocked `/predict`, and both image builds. It does not train.

The [original test split and score marker](ml/splits/v1.test-scored.json) are preserved. The expanded split and score marker have their own version.
