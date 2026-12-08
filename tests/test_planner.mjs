/*
 * Node tests for the browser planner. Run by pytest through
 * tests/test_planner.py so the Python suite stays the single entry point.
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const root = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const dataText = fs.readFileSync(path.join(root, "dashboard/data.js"), "utf8");
const data = JSON.parse(dataText.split("window.CROP_DATA = ")[1].replace(/;\s*$/, ""));
const { plan } = require(path.join(root, "dashboard/planner.js"));

const base = {
  season: "spring",
  day: 1,
  budget: 10000,
  slots: 100,
  fertilizer: "deluxe",
  speedGro: false,
  agriculturist: false,
  sve: false,
  processing: "raw",
  tiller: false,
  artisan: false
};

const vanilla = plan(data, base);
assert.equal(vanilla.winter, false);
assert.ok(vanilla.best, "vanilla plan should exist");
assert.ok(vanilla.best.totalCost <= base.budget, "budget must be respected");
assert.ok(vanilla.best.tiles <= base.slots, "slots must be respected");
assert.equal(vanilla.best.rows[0].crop.id, "vanilla:strawberry");
assert.equal(vanilla.best.tiles, 100);
assert.equal(vanilla.best.totalCost, 10000);
assert.ok(Math.abs(vanilla.best.totalNet - 91679.4) < 5, "strawberry net");
assert.ok(vanilla.alternatives.every((row) => row.crop.mod === "vanilla"));

const sve = plan(data, { ...base, sve: true, budget: 1000000 });
assert.ok(sve.best, "SVE plan should exist");
assert.equal(sve.best.rows[0].crop.id, "sve:joja_berry");
assert.equal(sve.best.tiles, 100);
assert.ok(sve.best.totalNet > vanilla.best.totalNet);

const late = plan(data, { ...base, day: 25, slots: 10 });
assert.equal(late.best, null, "spring day 25 leaves no harvest window");

const winter = plan(data, { ...base, season: "winter" });
assert.equal(winter.winter, true);
assert.equal(winter.best, null);

const broke = plan(data, { ...base, budget: 0 });
assert.equal(broke.best, null);
assert.ok(broke.skipped.tooExpensive > 0);

const shifted = plan(data, { ...base, day: 20, budget: 1000, slots: 1 });
assert.ok(shifted.best, "a late crop should still fit");
assert.equal(shifted.best.rows[0].crop.id, "vanilla:garlic");
assert.equal(shifted.best.rows[0].harvests, 2);
assert.equal(shifted.best.rows[0].firstHarvest, 24);
assert.equal(shifted.best.rows[0].lastHarvest, 28);

const keg = plan(data, { ...base, processing: "keg", artisan: true });
assert.ok(keg.best, "keg plan should exist");
assert.ok(keg.best.totalNet > vanilla.best.totalNet, "keg + Artisan should beat raw");

const grossOnly = plan(data, { ...base, sve: true, budget: 1000000000, slots: 3427 });
assert.ok(grossOnly.alternatives.every((row) => row.crop.seedPrice > 0));
assert.ok(grossOnly.alternatives.every((row) => !row.crop.name.includes("Ancient Fruit")));

// Every evaluated plan must satisfy the budget and slot constraints.
const mixed = plan(data, { ...base, sve: true, budget: 30000, slots: 40 });
assert.ok(mixed.best);
assert.ok(mixed.best.totalCost <= 30000);
assert.ok(mixed.best.tiles <= 40);
assert.ok(mixed.best.totalNet > 0);

console.log(JSON.stringify({
  vanilla: { net: Math.round(vanilla.best.totalNet), tiles: vanilla.best.tiles },
  sve: { crop: sve.best.rows[0].crop.id, net: Math.round(sve.best.totalNet) },
  late: late.best,
  winter: winter.winter,
  keg: Math.round(keg.best.totalNet),
  mixed: { tiles: mixed.best.tiles, net: Math.round(mixed.best.totalNet) }
}, null, 2));
