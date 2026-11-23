import type { Label } from "../contract";
import type { Bounds, Point } from "../geometry";
import { BIRD_BOB, FISH_BOB, ROAD_SPEED } from "./rules";

/** World units. The scene scales this box to fit its 4:3 frame. */
export const WORLD_WIDTH = 960;
export const WORLD_HEIGHT = 720;
export const GROUND_Y = 600;
/** Vehicles share this road, so they can run into each other. */
export const ROAD_Y = GROUND_Y + 50;
export const EDGE = 12;

/** Where an entity hangs from: its middle in the sky, the bottom of its drawing on the ground. */
export type Anchor = "center" | "base";

export const ANCHOR: Record<Label, Anchor> = {
  sun: "center",
  cloud: "center",
  tree: "base",
  flower: "base",
  car: "base",
  cat: "base",
  star: "center",
  moon: "center",
  rainbow: "center",
  bush: "base",
  bus: "base",
  bicycle: "base",
  dog: "base",
  bird: "center",
  fish: "center",
  house: "base",
  mountain: "base",
};

/** Longest side an entity settles at, in world units. Drawings outside the range are scaled into it. */
export const SIZE: Record<Label, readonly [number, number]> = {
  sun: [110, 170],
  cloud: [150, 250],
  tree: [150, 260],
  flower: [70, 130],
  car: [120, 200],
  cat: [80, 150],
  star: [45, 95],
  moon: [85, 145],
  rainbow: [155, 300],
  bush: [95, 165],
  bus: [145, 240],
  bicycle: [85, 150],
  dog: [85, 155],
  bird: [65, 130],
  fish: [50, 80],
  house: [135, 245],
  mountain: [210, 365],
};

const SKY_BOTTOM: Partial<Record<Label, number>> = {
  sun: 240,
  cloud: 320,
  star: 210,
  moon: 240,
  rainbow: 420,
  bird: 485,
};

export type DrawingStroke = { points: Point[]; width: number };

/** Strokes in world units, relative to the anchor. */
export type Drawing = { strokes: DrawingStroke[]; width: number; height: number };

export type Sketch = {
  label: Label;
  strokes: { points: readonly Point[]; width: number }[];
  bounds: Bounds;
  canvas: { width: number; height: number };
};

export function clamp(value: number, low: number, high: number): number {
  return Math.min(high, Math.max(low, value));
}

/** World units per canvas pixel. The canvas and the world share a 4:3 frame. */
function worldScale(canvas: { width: number; height: number }): number {
  return Math.min(WORLD_WIDTH / canvas.width, WORLD_HEIGHT / canvas.height);
}

export function toWorldPoint(point: Point, canvas: { width: number; height: number }): Point {
  const k = worldScale(canvas);
  return [point[0] * k, point[1] * k];
}

/** The drawing in world units and the world point it hangs from, where it was drawn. */
export function toWorld(sketch: Sketch): { drawing: Drawing; at: Point } {
  const k = worldScale(sketch.canvas);
  const { minX, minY, maxX, maxY } = sketch.bounds;
  const at: Point = [((minX + maxX) / 2) * k, (ANCHOR[sketch.label] === "base" ? maxY : (minY + maxY) / 2) * k];
  const strokes = sketch.strokes.map((stroke) => ({
    points: stroke.points.map(([x, y]): Point => [x * k - at[0], y * k - at[1]]),
    width: stroke.width * k,
  }));
  return { drawing: { strokes, width: (maxX - minX) * k, height: (maxY - minY) * k }, at };
}

export function restScale(label: Label, drawing: Drawing): number {
  const longest = Math.max(drawing.width, drawing.height, 1);
  const [low, high] = SIZE[label];
  return clamp(longest, low, high) / longest;
}

/** Near where it was drawn, within its part of the scene. */
export function restPosition(label: Label, at: Point, drawing: Drawing, scale: number): Point {
  const halfWidth = (drawing.width * scale) / 2;
  const height = drawing.height * scale;
  const x = clamp(at[0], halfWidth + EDGE, WORLD_WIDTH - halfWidth - EDGE);
  const skyBottom = SKY_BOTTOM[label];
  if (skyBottom !== undefined) {
    const headroom = label === "bird" ? BIRD_BOB : 0;
    return [x, clamp(at[1], height / 2 + EDGE + headroom, skyBottom)];
  }
  if (ROAD_SPEED[label]) {
    return [x, ROAD_Y];
  }
  if (label === "fish") {
    const inset = height / 2 + EDGE + FISH_BOB;
    return [x, clamp(at[1], GROUND_Y + inset, WORLD_HEIGHT - inset)];
  }
  if (label === "house") {
    return [x, clamp(at[1], height + EDGE, WORLD_HEIGHT - EDGE)];
  }
  if (label === "mountain") {
    return [x, GROUND_Y];
  }
  return [x, clamp(at[1], GROUND_Y, GROUND_Y + 80)];
}
