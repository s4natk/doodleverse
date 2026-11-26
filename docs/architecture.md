# Architecture

The browser sends one sketch. Python classifies it. The browser runs the world.

```text
strokes -> inference -> class, score, top 3 -> confirm -> entity
```

Python does not step the simulation. Positions, growth, rain, and collisions stay in the browser. The model returns a class, not a behavior.

The request is strokes plus the canvas size, not a screenshot. `strokes_to_model_input` frames those points into a 28×28 float image. Training rows are already 28×28 and only pass through `normalize_quickdraw_bitmap`. Both end as ink-high values in [0, 1]. Google rendered the training bitmaps. This rasterizer did not. Details are in `docs/experiments.md`.

The first six softmax indices remain sun, cloud, tree, flower, car, cat. The expanded model appends star, moon, rainbow, bush, bus, bicycle, dog, bird, fish, house, and mountain in that order. The API accepts either exact ordered sidecar, warms the model, and checks its output width. A Vitest test checks the TypeScript order and sketch limits against the Python definitions.

In the browser the sketch is the stroke list. Recognize locks the canvas and sends that list, the canvas size, and the client's label contract. A confident answer is confirmed with one tap. An uncertain answer waits for the person to pick from the top three or the full category grid. Drawing again after an answer drops the answer and keeps the strokes.

The sketch layer sits over the world. A confirmed drawing becomes an entity made of its own strokes, starting where it was drawn and settling over 0.6 s into its class's placement band and size range.

One PixiJS ticker runs the world. Each frame hands its elapsed time to a fixed-timestep clock, 1/60 s per step, a frame counting for at most 0.25 s and at most 30 steps, and the simulation steps that many times. Rendering only reads poses. Vitest exercises the simulation and Matter.js independently from rendering. [Placement and size](../apps/web/lib/world/layout.ts) · [Speeds and animation rules](../apps/web/lib/world/rules.ts) · [Palettes](../apps/web/lib/world/palette.ts)

- Sun: pulses, glows, and brings daylight. One sun gives 0.85 of full day, two give all of it.
- Cloud: drifts and wraps. A tap on it toggles rain, which falls from the middle of the cloud and follows it.
- Tree: grows from a sapling. In the rain it grows four times faster and up to 1.25 times its usual size.
- Flower: grows from a bud and sways. Rain soaks in and dries over time. With water and daylight together it opens, swells, and turns from muted to vivid.
- Car: a Matter.js body on a shared road line. It holds its own speed, hops and turns away when it hits a wall or another car.
- Cat: sits, then wanders to a spot on the ground, bending in depth around tree trunks. A car close by makes it hop and run the other way.
- Star, moon, and rainbow occupy the sky. Stars twinkle in place, moons drift slowly and wrap, and rainbows use a multicolour stroke palette.
- Bushes share rain-fed tree growth. Houses anchor near where they were drawn, and mountains settle along the horizon behind foreground entities.
- Buses and bicycles use the same road, collision rules, and boundary handling as cars, with their own scales and cruising speeds.
- Dogs use ground navigation and vehicle avoidance. Birds and fish move in bounded sky and low-world bands, bobbing and turning at the edges.

A quick pencil tap that lands on a cloud goes to the world instead of drawing a dot. Removing an entity destroys its display objects and its physics body. Tearing the scene down also removes the ticker callback, the shared glow texture, the sky gradients, and the Matter collision callback. The world and the pages animate whatever the system's motion setting.

A frozen model is `model.keras` plus `sidecar.json`. The sidecar holds the label order, the input contract, the rasterizer settings, and the gate thresholds, so whatever serves the model reads them from there instead of repeating them. The deployed service copies the same two files from a versioned S3 prefix once at startup ([deploy.md](deploy.md)).
