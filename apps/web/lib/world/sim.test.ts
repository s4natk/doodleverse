import { describe, expect, it } from "vitest";

import type { Label } from "../contract";
import { STEP } from "./clock";
import { EDGE, GROUND_Y, ROAD_Y, WORLD_HEIGHT, WORLD_WIDTH, type Sketch } from "./layout";
import { mixColor } from "./palette";
import {
  BLOOM_SWELL,
  BUD,
  CAR_SPEED_MIN,
  DRY_SECONDS,
  FLOWER_GROW_SECONDS,
  FLOWER_SWAY,
  RAIN_MAX_GROWTH,
  SAPLING,
  SPAWN_SECONDS,
  SUN_LIGHT,
  SUN_PULSE,
  TREE_GROW_SECONDS,
  WILT_SECONDS,
} from "./rules";
import { physicsListeners } from "./cars";
import { clearWorld, createWorld, pose, rainSpan, resetWorld, spawn, step, tapCloud, type World } from "./sim";

function sketch(label: Label, minX = 100, minY = 100, size = 60): Sketch {
  return {
    label,
    strokes: [{ points: [[minX, minY], [minX + size, minY + size]], width: 8 }],
    bounds: { minX, minY, maxX: minX + size, maxY: minY + size },
    canvas: { width: 960, height: 720 },
  };
}

function run(world: World, seconds: number): void {
  for (let index = 0; index < Math.round(seconds / STEP); index += 1) {
    step(world);
  }
}

describe("spawning", () => {
  it("starts where it was drawn and settles where its class lives", () => {
    const world = createWorld();
    const tree = spawn(world, sketch("tree", 300, 100, 200));
    const start = pose(tree);
    expect([start.x, start.y, start.scale]).toEqual([400, 300, 1]);
    run(world, SPAWN_SECONDS + STEP);
    const end = pose(tree);
    expect(end.settled).toBe(1);
    expect([end.x, end.y]).toEqual([tree.rest.x, tree.rest.y]);
    expect(end.scale).toBeCloseTo(tree.rest.scale * SAPLING, 1);
  });

  it("closes in on the resting spot every step of the move", () => {
    const world = createWorld();
    const sun = spawn(world, sketch("sun", 400, 500, 80));
    let distance = Infinity;
    for (let index = 0; index < SPAWN_SECONDS / STEP; index += 1) {
      const now = pose(sun);
      const next = Math.hypot(now.x - sun.rest.x, now.y - sun.rest.y);
      expect(next).toBeLessThanOrEqual(distance + 1e-9);
      distance = next;
      step(world);
    }
  });

  it("places and phases the same sketch the same way every time", () => {
    const first = spawn(createWorld(), sketch("cloud"));
    const again = spawn(createWorld(), sketch("cloud"));
    expect([again.rest, again.phase, again.drift]).toEqual([first.rest, first.phase, first.drift]);
  });
});

describe("expanded world", () => {
  it("twinkles and drifts without changing daylight, and keeps decoration still", () => {
    const world = createWorld();
    const star = spawn(world, sketch("star", 180, 100));
    const moon = spawn(world, sketch("moon", 420, 140));
    const rainbow = spawn(world, sketch("rainbow", 560, 180, 200));
    const house = spawn(world, sketch("house", 380, 250, 175));
    const mountain = spawn(world, sketch("mountain", 620, 300, 230));
    run(world, SPAWN_SECONDS + STEP);
    const before = [rainbow, house, mountain].map(pose);
    const glow = pose(star).glow;
    const moonX = pose(moon).x;
    run(world, 1.2);
    expect(pose(star).glow).not.toBeCloseTo(glow, 2);
    expect(pose(star).x).toBe(star.rest.x);
    expect(pose(moon).x).not.toBeCloseTo(moonX, 2);
    expect(world.sunlight).toBe(0);
    expect([rainbow, house, mountain].map(pose)).toEqual(before);
    expect([pose(house).x, pose(house).y]).toEqual([467.5, 425]);
    expect(pose(mountain).y).toBe(GROUND_Y);
  });

  it("grows a bush faster in the rain without moving it", () => {
    const world = createWorld();
    const cloud = spawn(world, sketch("cloud", 400, 140, 140));
    cloud.drift = 0;
    const wet = spawn(world, sketch("bush", 410, 500, 100));
    const dry = spawn(world, sketch("bush", 160, 500, 100));
    run(world, SPAWN_SECONDS + STEP);
    expect(tapCloud(world, pose(cloud).x, pose(cloud).y)).toBe(cloud);
    expect(tapCloud(world, pose(wet).x, pose(wet).y)).toBeNull();
    run(world, 2);
    expect(wet.growth).toBeGreaterThan(dry.growth);
    expect(pose(wet).x).toBe(wet.rest.x);
    expect(pose(wet).y).toBe(wet.rest.y);
  });

  it("puts buses and bicycles on the shared road, with moving physics bodies", () => {
    const world = createWorld();
    const bus = spawn(world, sketch("bus", 140, 500, 150));
    const bicycle = spawn(world, sketch("bicycle", 620, 500, 95));
    expect(world.traffic.cars.size).toBe(0);
    run(world, SPAWN_SECONDS + 0.5);
    for (const entity of [bus, bicycle]) {
      expect(world.traffic.cars.has(entity.id)).toBe(true);
      expect(pose(entity).x).not.toBeCloseTo(entity.rest.x, 1);
      expect(pose(entity).y).toBeCloseTo(ROAD_Y, 0);
    }
    clearWorld(world);
    expect(world.traffic.cars.size).toBe(0);
  });

  it("walks a dog along the ground and reacts to a passing bus", () => {
    const world = createWorld();
    const dog = spawn(world, sketch("dog", 430, 540, 110));
    spawn(world, sketch("bus", 380, 510, 135));
    run(world, SPAWN_SECONDS + 0.2);
    expect(dog.walker?.mood).toBe("flee");
    expect(dog.x).not.toBeCloseTo(dog.rest.x, 1);
    expect(dog.y).toBeGreaterThanOrEqual(GROUND_Y);
    expect(dog.y).toBeLessThan(WORLD_HEIGHT);
  });

  it.each(["bird", "fish"] as const)("bobs and turns a %s at the edge of its band", (label) => {
    const world = createWorld();
    const animal = spawn(world, sketch(label, 420, 270, 65));
    const halfWidth = (animal.drawing.width * animal.rest.scale) / 2;
    animal.x = WORLD_WIDTH - halfWidth - EDGE - 1;
    animal.drift = 40;
    animal.facing = 1;
    animal.startFacing = 1;
    run(world, SPAWN_SECONDS + 0.6);
    const first = pose(animal);
    expect(first.mirror).toBe(-1);
    expect(animal.drift).toBeLessThan(0);
    expect(first.x + halfWidth).toBeLessThan(WORLD_WIDTH);
    run(world, 1);
    const second = pose(animal);
    expect(second.x).toBeLessThan(first.x);
    expect(second.y).not.toBeCloseTo(first.y, 1);
    if (label === "bird") {
      expect(second.y).toBeLessThan(GROUND_Y);
    } else {
      expect(second.y).toBeGreaterThan(GROUND_Y);
      expect(second.y).toBeLessThan(WORLD_HEIGHT);
    }
  });
});

describe("sun", () => {
  it("pulses a few percent, glows, and brings daylight", () => {
    const world = createWorld();
    const sun = spawn(world, sketch("sun"));
    let low = Infinity;
    let high = 0;
    for (let index = 0; index < 8 / STEP; index += 1) {
      step(world);
      const now = pose(sun);
      if (now.settled === 1) {
        low = Math.min(low, now.scale / sun.rest.scale);
        high = Math.max(high, now.scale / sun.rest.scale);
        expect(now.glow).toBeGreaterThan(0.3);
      }
    }
    expect(low).toBeCloseTo(1 - SUN_PULSE, 2);
    expect(high).toBeCloseTo(1 + SUN_PULSE, 2);
    expect(world.sunlight).toBeCloseTo(SUN_LIGHT, 2);
  });

  it("fades the daylight once the sun is gone", () => {
    const world = createWorld();
    spawn(world, sketch("sun"));
    run(world, 8);
    world.entities.length = 0;
    run(world, 8);
    expect(world.sunlight).toBeLessThan(0.01);
  });

  it("does not pulse in step with a second sun", () => {
    const world = createWorld();
    const [one, two] = [spawn(world, sketch("sun")), spawn(world, sketch("sun", 600))];
    run(world, 2);
    expect(pose(one).scale / one.rest.scale).not.toBeCloseTo(pose(two).scale / two.rest.scale, 3);
    expect(world.sunlight).toBeGreaterThan(SUN_LIGHT - 0.2);
  });
});

describe("cloud", () => {
  it("drifts only after it settles, and wraps around the edges", () => {
    const world = createWorld();
    const cloud = spawn(world, sketch("cloud", 400, 80, 120));
    run(world, SPAWN_SECONDS - STEP);
    expect(cloud.x).toBe(cloud.rest.x);
    run(world, 1);
    expect(Math.sign(cloud.x - cloud.rest.x)).toBe(Math.sign(cloud.drift));
    const half = (cloud.drawing.width * cloud.rest.scale) / 2;
    run(world, (WORLD_WIDTH + 2 * half) / Math.abs(cloud.drift) + 1);
    expect(cloud.x).toBeGreaterThan(-half - 1);
    expect(cloud.x).toBeLessThan(WORLD_WIDTH + half + 1);
  });
});

describe("tree", () => {
  it("grows from a sapling to full size and stops", () => {
    const world = createWorld();
    const tree = spawn(world, sketch("tree", 300, 300, 200));
    run(world, SPAWN_SECONDS + STEP);
    let previous = pose(tree).scale;
    for (let second = 0; second < TREE_GROW_SECONDS; second += 1) {
      run(world, 1);
      const now = pose(tree).scale;
      expect(now).toBeGreaterThan(previous);
      previous = now;
    }
    run(world, 5);
    expect(pose(tree).scale).toBeCloseTo(tree.rest.scale, 6);
  });
});

describe("flower", () => {
  function grownFlower(): { world: World; flower: ReturnType<typeof spawn> } {
    const world = createWorld();
    const flower = spawn(world, sketch("flower", 300, 300, 100));
    run(world, SPAWN_SECONDS + FLOWER_GROW_SECONDS + 1);
    return { world, flower };
  }

  it("grows from a bud and sways", () => {
    const world = createWorld();
    const flower = spawn(world, sketch("flower", 300, 300, 100));
    run(world, SPAWN_SECONDS + STEP);
    expect(pose(flower).scale).toBeCloseTo(flower.rest.scale * BUD, 1);
    let tilt = 0;
    for (let index = 0; index < FLOWER_GROW_SECONDS / STEP; index += 1) {
      step(world);
      tilt = Math.max(tilt, Math.abs(pose(flower).rotation));
    }
    expect(pose(flower).scale).toBeCloseTo(flower.rest.scale, 2);
    expect(tilt).toBeGreaterThan(FLOWER_SWAY * 0.9);
  });

  it("opens only with both sun and water", () => {
    const dry = grownFlower();
    spawn(dry.world, sketch("sun", 600, 100, 80));
    run(dry.world, 10);
    expect(dry.flower.bloom).toBe(0);

    const dark = grownFlower();
    dark.flower.water = 1;
    run(dark.world, 3);
    expect(dark.flower.bloom).toBe(0);

    const both = grownFlower();
    both.flower.water = 1;
    spawn(both.world, sketch("sun", 600, 100, 80));
    run(both.world, 6);
    expect(both.flower.bloom).toBe(1);
    expect(pose(both.flower).scale).toBeCloseTo(both.flower.rest.scale * (1 + BLOOM_SWELL), 2);
    expect(pose(both.flower).bloom).toBe(1);
  });

  it("closes again once the light is gone, and dries out", () => {
    const { world, flower } = grownFlower();
    flower.water = 1;
    spawn(world, sketch("sun", 600, 100, 80));
    run(world, 6);
    world.entities.splice(world.entities.findIndex((entity) => entity.label === "sun"), 1);
    run(world, 6 + WILT_SECONDS);
    expect(flower.bloom).toBe(0);
    expect(flower.water).toBeLessThan(1 - 16 / DRY_SECONDS + 0.01);
  });
});

describe("rain", () => {
  function settledCloud(world: World, minX = 300): ReturnType<typeof spawn> {
    const cloud = spawn(world, sketch("cloud", minX, 80, 160));
    cloud.drift = 0;
    run(world, SPAWN_SECONDS + STEP);
    return cloud;
  }

  it("toggles when the cloud is tapped, and only that cloud", () => {
    const world = createWorld();
    const left = settledCloud(world, 100);
    const right = settledCloud(world, 650);
    expect(tapCloud(world, right.x, right.rest.y)).toBe(right);
    expect([left.raining, right.raining]).toEqual([false, true]);
    expect(tapCloud(world, 480, 500)).toBeNull();
    tapCloud(world, right.x, right.rest.y);
    expect(right.raining).toBe(false);
  });

  it("waters the flower under it, which then opens in the sun", () => {
    const world = createWorld();
    const cloud = settledCloud(world, 300);
    const under = spawn(world, sketch("flower", cloud.x - 30, 400, 60));
    const away = spawn(world, sketch("flower", 820, 400, 60));
    spawn(world, sketch("sun", 40, 40, 80));
    tapCloud(world, cloud.x, cloud.rest.y);
    run(world, 4);
    expect(under.water).toBeGreaterThan(0.9);
    expect(away.water).toBe(0);
    expect(under.bloom).toBeGreaterThan(0.5);
    expect(away.bloom).toBe(0);
  });

  it("grows the tree under it faster and past its usual size", () => {
    const world = createWorld();
    const cloud = settledCloud(world, 300);
    const wet = spawn(world, sketch("tree", cloud.x - 50, 300, 100));
    const dry = spawn(world, sketch("tree", 750, 300, 100));
    tapCloud(world, cloud.x, cloud.rest.y);
    run(world, TREE_GROW_SECONDS / 2);
    expect(wet.growth).toBe(RAIN_MAX_GROWTH);
    expect(dry.growth).toBeLessThan(0.6);
    expect(pose(wet).scale).toBeCloseTo(wet.rest.scale * RAIN_MAX_GROWTH, 6);
    tapCloud(world, cloud.x, cloud.rest.y);
    run(world, TREE_GROW_SECONDS);
    expect(wet.growth).toBe(RAIN_MAX_GROWTH);
    expect(dry.growth).toBe(1);
  });

  it("follows the cloud as it drifts", () => {
    const world = createWorld();
    const cloud = settledCloud(world, 300);
    tapCloud(world, cloud.x, cloud.rest.y);
    const [left] = rainSpan(cloud)!;
    cloud.drift = 40;
    run(world, 2);
    expect(rainSpan(cloud)![0]).toBeCloseTo(left + 80, 0);
  });
});

describe("car", () => {
  function car(world: World, minX: number, facing: number): ReturnType<typeof spawn> {
    const entity = spawn(world, sketch("car", minX, 520, 120));
    entity.facing = facing;
    entity.startFacing = facing;
    return entity;
  }

  it("drives along the road at its own speed once it has settled", () => {
    const world = createWorld();
    const entity = car(world, 300, 1);
    run(world, SPAWN_SECONDS + 0.2);
    const start = entity.x;
    run(world, 2);
    expect(entity.x - start).toBeCloseTo(entity.speed * 2, -1);
    expect(entity.speed).toBeGreaterThanOrEqual(CAR_SPEED_MIN);
    expect(Math.abs(entity.y - ROAD_Y)).toBeLessThan(1);
  });

  it("turns around at the edge of the world and is drawn mirrored", () => {
    const world = createWorld();
    const entity = car(world, 800, 1);
    run(world, 8);
    expect(entity.facing).toBe(-1);
    expect(pose(entity).mirror).toBe(-1);
    expect(entity.x + 60).toBeLessThanOrEqual(WORLD_WIDTH + 1);
  });

  it("two cars that meet head-on turn away from each other without overlapping", () => {
    const world = createWorld();
    const left = car(world, 250, 1);
    const right = car(world, 590, -1);
    let closest = Infinity;
    for (let index = 0; index < 6 / STEP; index += 1) {
      step(world);
      if (left.age > SPAWN_SECONDS + STEP) {
        closest = Math.min(closest, right.x - left.x);
      }
    }
    expect([left.facing, right.facing]).toEqual([-1, 1]);
    expect(closest).toBeGreaterThan(120 - 4);
  });

  it("leaves no bodies behind when cleared", () => {
    const world = createWorld();
    car(world, 300, 1);
    run(world, 1);
    expect(world.traffic.engine.world.bodies.length).toBe(4);
    expect(physicsListeners(world.traffic.engine)).toBe(1);
    clearWorld(world);
    expect(world.traffic.engine.world.bodies.length).toBe(3);
    expect(physicsListeners(world.traffic.engine)).toBe(1);
  });
});

describe("clear and reset", () => {
  it("clear empties the world and lets the daylight fade", () => {
    const world = createWorld();
    spawn(world, sketch("sun"));
    spawn(world, sketch("tree"));
    run(world, 6);
    clearWorld(world);
    expect(world.entities).toEqual([]);
    expect(world.sunlight).toBeGreaterThan(0.5);
    run(world, 8);
    expect(world.sunlight).toBeLessThan(0.01);
  });

  it("reset is dark at once, and new entities never reuse an id", () => {
    const world = createWorld();
    const before = spawn(world, sketch("sun"));
    run(world, 6);
    resetWorld(world);
    expect([world.entities.length, world.sunlight]).toEqual([0, 0]);
    expect(spawn(world, sketch("cloud")).id).toBeGreaterThan(before.id);
  });
});

describe("palette", () => {
  it("mixes colors channel by channel", () => {
    expect(mixColor(0x000000, 0xffffff, 0.5)).toBe(0x808080);
    expect(mixColor(0x102030, 0x102030, 0.7)).toBe(0x102030);
    expect(mixColor(0xff0000, 0x0000ff, 2)).toBe(0x0000ff);
  });
});
