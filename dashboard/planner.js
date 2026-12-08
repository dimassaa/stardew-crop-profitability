/*
 * Crop planner: "I am on day D with G gold and T tiles — what should I plant?"
 *
 * Pure logic, no DOM. Loaded in the browser as `CropPlanner` and in Node via
 * `require` for the parity test. The planner consumes the same precomputed
 * `window.CROP_DATA` pack as the dashboard: `sims` are day-1 schedules,
 * `prices` already include quality EV, Tiller, Artisan, and aging.
 *
 * Budget model: every tile is an independent item with a seed cost and a net
 * return over the remaining window. The exact integer optimum is a knapsack;
 * for identical per-tile items the LP optimum is a mix of at most two crops,
 * so the planner evaluates three families and picks the best total:
 *   - greedy by net per tile (slots-first),
 *   - greedy by net per gold (budget-first),
 *   - every single-crop all-in plan.
 * This is near-optimal and deterministic, not a solver. It is labelled as a
 * recommendation, not a proof of optimality.
 */
(function (root, factory) {
  "use strict";
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.CropPlanner = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var SEASONS = ["spring", "summer", "fall", "winter"];
  var MAX_SLOTS = 3427;
  var MAX_BUDGET = 1000000000;

  function toInt(value, fallback) {
    var number = parseInt(value, 10);
    return isNaN(number) ? fallback : number;
  }

  function clamp(value, low, high) {
    return Math.max(low, Math.min(high, value));
  }

  function growthVariant(speedGro, agriculturist) {
    if (speedGro && agriculturist) return "speed+agri";
    if (speedGro) return "speed";
    if (agriculturist) return "agri";
    return "plain";
  }

  function priceKey(cropId, fertilizer, tiller, processing, artisan) {
    return cropId + "|" + fertilizer + "|" + String(tiller).toLowerCase() +
      "|" + processing + "|" + String(artisan).toLowerCase();
  }

  function simKey(cropId, season, variant) {
    return cropId + "|" + season + "|" + variant;
  }

  function normalize(rawInput) {
    var input = rawInput || {};
    var season = SEASONS.indexOf(input.season) >= 0 ? input.season : "spring";
    var processing = input.processing || "raw";
    return {
      season: season,
      day: clamp(toInt(input.day, 1), 1, 28),
      budget: clamp(toInt(input.budget, 0), 0, MAX_BUDGET),
      slots: clamp(toInt(input.slots, 0), 0, MAX_SLOTS),
      fertilizer: input.fertilizer || "none",
      speedGro: !!input.speedGro,
      agriculturist: !!input.agriculturist,
      sve: !!input.sve,
      processing: processing,
      tiller: !!input.tiller && processing === "raw",
      artisan: !!input.artisan && processing !== "raw"
    };
  }

  /*
   * Evaluate every crop that can still be planted on `day` of `season`.
   * Revenue is `units * unitPrice + stackBonus` per harvest; the quality bonus
   * belongs to one item, matching the game and the exported pack. Seed cost is
   * one seed for a regrow crop, one per cycle for a single-harvest crop.
   */
  function collect(data, input) {
    var variant = growthVariant(input.speedGro, input.agriculturist);
    var offset = input.day - 1;
    var skipped = {
      seedUnknown: 0,
      notInSeason: 0,
      noPrice: 0,
      noHarvest: 0,
      tooExpensive: 0,
      unprofitable: 0
    };
    var candidates = [];

    (data.crops || []).forEach(function (crop) {
      if (!input.sve && crop.mod === "sve") return;
      if (!crop.seedPrice || crop.seedPrice <= 0) {
        skipped.seedUnknown += 1;
        return;
      }
      var sim = data.sims[simKey(crop.id, input.season, variant)];
      if (!sim || !sim.feasible) {
        skipped.notInSeason += 1;
        return;
      }
      var price = data.prices[priceKey(
        crop.id, input.fertilizer, input.tiller, input.processing, input.artisan
      )];
      if (!price) {
        skipped.noPrice += 1;
        return;
      }

      var windowEnd = sim.windowDays;
      var harvests = sim.harvests.filter(function (harvest) {
        return harvest.day + offset <= windowEnd;
      });
      if (!harvests.length) {
        skipped.noHarvest += 1;
        return;
      }

      var revenue = harvests.reduce(function (sum, harvest) {
        return sum + harvest.units * price.unitPrice + price.stackBonus;
      }, 0);
      var seedCost = crop.regrowDays
        ? crop.seedPrice
        : crop.seedPrice * harvests.length;
      var net = revenue - seedCost;
      if (net <= 0) {
        skipped.unprofitable += 1;
        return;
      }
      if (seedCost > input.budget) {
        skipped.tooExpensive += 1;
        return;
      }

      var remainingDays = windowEnd - offset;
      candidates.push({
        crop: crop,
        price: price,
        harvests: harvests.length,
        firstHarvest: harvests[0].day + offset,
        lastHarvest: harvests[harvests.length - 1].day + offset,
        costPerTile: seedCost,
        netPerTile: net,
        netPerDay: remainingDays > 0 ? net / remainingDays : 0,
        remainingDays: remainingDays
      });
    });

    return { candidates: candidates, skipped: skipped, variant: variant };
  }

  function summarize(rows, budget, slots) {
    var totalCost = 0;
    var totalNet = 0;
    var tiles = 0;
    rows.forEach(function (row) {
      totalCost += row.totalCost;
      totalNet += row.totalNet;
      tiles += row.tiles;
    });
    return {
      rows: rows.slice().sort(function (a, b) { return b.totalNet - a.totalNet; }),
      totalCost: totalCost,
      totalNet: totalNet,
      tiles: tiles,
      remainingGold: budget - totalCost,
      remainingSlots: slots - tiles,
      roi: totalCost > 0 ? totalNet / totalCost : 0
    };
  }

  function greedy(candidates, order, budget, slots) {
    var remainingGold = budget;
    var remainingSlots = slots;
    var rows = [];
    order.forEach(function (candidate) {
      if (remainingSlots <= 0) return;
      var count = Math.min(
        remainingSlots,
        Math.floor(remainingGold / candidate.costPerTile)
      );
      if (count <= 0) return;
      rows.push({
        crop: candidate.crop,
        costPerTile: candidate.costPerTile,
        netPerTile: candidate.netPerTile,
        harvests: candidate.harvests,
        firstHarvest: candidate.firstHarvest,
        lastHarvest: candidate.lastHarvest,
        netPerDay: candidate.netPerDay,
        tiles: count,
        totalCost: count * candidate.costPerTile,
        totalNet: count * candidate.netPerTile
      });
      remainingGold -= count * candidate.costPerTile;
      remainingSlots -= count;
    });
    return summarize(rows, budget, slots);
  }

  function allIn(candidate, budget, slots) {
    var count = Math.min(slots, Math.floor(budget / candidate.costPerTile));
    if (count <= 0) return null;
    return summarize([
      {
        crop: candidate.crop,
        costPerTile: candidate.costPerTile,
        netPerTile: candidate.netPerTile,
        harvests: candidate.harvests,
        firstHarvest: candidate.firstHarvest,
        lastHarvest: candidate.lastHarvest,
        netPerDay: candidate.netPerDay,
        tiles: count,
        totalCost: count * candidate.costPerTile,
        totalNet: count * candidate.netPerTile
      }
    ], budget, slots);
  }


  /*
   * Best integer mix of two crops. With two constraints (gold, tiles) the LP
   * optimum sits at an axis or at the slots/budget intersection, so evaluating
   * those vertices plus their integer neighbours finds the best 2-crop plan.
   */
  function combo(a, x, b, y, budget, slots) {
    x = Math.floor(x);
    y = Math.floor(y);
    if (x < 0 || y < 0) return null;
    if (x + y > slots) y = slots - x;
    if (y < 0) return null;
    while (x * a.costPerTile + y * b.costPerTile > budget && y > 0) y -= 1;
    while (x * a.costPerTile + y * b.costPerTile > budget && x > 0) x -= 1;
    if (x === 0 && y === 0) return null;
    var rows = [];
    if (x > 0) {
      rows.push({
        crop: a.crop, costPerTile: a.costPerTile, netPerTile: a.netPerTile,
        harvests: a.harvests, firstHarvest: a.firstHarvest, lastHarvest: a.lastHarvest,
        netPerDay: a.netPerDay, tiles: x,
        totalCost: x * a.costPerTile, totalNet: x * a.netPerTile
      });
    }
    if (y > 0) {
      rows.push({
        crop: b.crop, costPerTile: b.costPerTile, netPerTile: b.netPerTile,
        harvests: b.harvests, firstHarvest: b.firstHarvest, lastHarvest: b.lastHarvest,
        netPerDay: b.netPerDay, tiles: y,
        totalCost: y * b.costPerTile, totalNet: y * b.netPerTile
      });
    }
    return summarize(rows, budget, slots);
  }

  function bestPair(a, b, budget, slots) {
    if (a === b) return allIn(a, budget, slots);
    var maxA = Math.min(slots, Math.floor(budget / a.costPerTile));
    var maxB = Math.min(slots, Math.floor(budget / b.costPerTile));
    var candidates = [];
    function add(plan) { if (plan) candidates.push(plan); }
    add(combo(a, maxA, b, 0, budget, slots));
    add(combo(a, 0, b, maxB, budget, slots));
    add(combo(a, maxA, b, Math.floor((budget - maxA * a.costPerTile) / b.costPerTile), budget, slots));
    add(combo(a, Math.floor((budget - maxB * b.costPerTile) / a.costPerTile), b, maxB, budget, slots));
    if (a.costPerTile !== b.costPerTile) {
      var x = (budget - slots * b.costPerTile) / (a.costPerTile - b.costPerTile);
      [Math.floor(x), Math.ceil(x), Math.floor(x) - 1, Math.ceil(x) + 1].forEach(function (xx) {
        add(combo(a, xx, b, slots - xx, budget, slots));
        add(combo(a, xx, b, Math.floor((budget - xx * a.costPerTile) / b.costPerTile), budget, slots));
      });
    }
    return candidates.reduce(function (best, plan) { return better(best, plan); }, null);
  }

  function better(a, b) {
    if (!a) return b;
    if (!b) return a;
    if (a.totalNet !== b.totalNet) return a.totalNet > b.totalNet ? a : b;
    if (a.tiles !== b.tiles) return a.tiles > b.tiles ? a : b;
    return a.totalCost <= b.totalCost ? a : b;
  }

  function plan(data, rawInput) {
    var input = normalize(rawInput);
    if (!data || !data.crops || !data.sims || !data.prices) {
      throw new Error("planner: CROP_DATA is incomplete");
    }
    if (input.season === "winter") {
      return {
        winter: true,
        input: input,
        candidates: 0,
        best: null,
        alternatives: [],
        skipped: {
          seedUnknown: 0, notInSeason: 0, noPrice: 0,
          noHarvest: 0, tooExpensive: 0, unprofitable: 0
        }
      };
    }

    var collected = collect(data, input);
    var candidates = collected.candidates;
    var byNet = candidates.slice().sort(function (a, b) {
      return b.netPerTile - a.netPerTile || a.costPerTile - b.costPerTile;
    });
    var byRoi = candidates.slice().sort(function (a, b) {
      return (b.netPerTile / b.costPerTile) - (a.netPerTile / a.costPerTile);
    });

    var best = null;
    if (input.slots > 0 && input.budget > 0 && candidates.length) {
      best = better(best, greedy(candidates, byNet, input.budget, input.slots));
      best = better(best, greedy(candidates, byRoi, input.budget, input.slots));
      candidates.forEach(function (candidate) {
        best = better(best, allIn(candidate, input.budget, input.slots));
        candidates.forEach(function (partner) {
          if (candidate !== partner) {
            best = better(best, bestPair(candidate, partner, input.budget, input.slots));
          }
        });
      });
    }

    var alternatives = byNet.slice(0, 8).map(function (candidate) {
      var maxTiles = Math.min(
        input.slots,
        Math.floor(input.budget / candidate.costPerTile)
      );
      return {
        crop: candidate.crop,
        netPerTile: candidate.netPerTile,
        costPerTile: candidate.costPerTile,
        netPerDay: candidate.netPerDay,
        harvests: candidate.harvests,
        firstHarvest: candidate.firstHarvest,
        lastHarvest: candidate.lastHarvest,
        allInTiles: Math.max(0, maxTiles),
        allInNet: Math.max(0, maxTiles) * candidate.netPerTile
      };
    }).filter(function (row) { return row.allInTiles > 0; });

    return {
      winter: false,
      input: input,
      variant: collected.variant,
      candidates: candidates.length,
      skipped: collected.skipped,
      best: best,
      alternatives: alternatives
    };
  }

  return { plan: plan, SEASONS: SEASONS, MAX_SLOTS: MAX_SLOTS };
});
