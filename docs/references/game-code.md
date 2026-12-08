# Game code references (Stardew Valley 1.6)

The economic model in `scripts/model.py` is a replica of three game code paths.
Every constant and branch below was read from the decompiled 1.6.8 source, not
inferred from the wiki.

- Repository: <https://github.com/Dannode36/StardewValleyDecompiled>
- Branch: `1.6.8`
- Pinned commit: `5844070873dcdd35f69750518e9fe0322f6523d9` (2025-01-21)
- File paths are relative to the repo root and contain a space: `Stardew Valley/...`.
- Raw file URL pattern:
  `https://raw.githubusercontent.com/Dannode36/StardewValleyDecompiled/5844070873dcdd35f69750518e9fe0322f6523d9/Stardew%20Valley/<path>`

The `1.6.8` branch is the 1.6 target; the `main` branch has the same line
numbers for these methods at commit `5225ef4` (2024-10-22), so the citations
hold for both snapshots of 1.6.

## Quality rolls — `Crop.harvest`

`Stardew Valley/StardewValley/Crop.cs`, method at line 475, quality block at
lines 551-566:

| Line | Code |
| ---- | ---- |
| 551 | `fertilizerQualityLevel = soil.GetFertilizerQualityBoostLevel()` |
| 552 | `chanceForGoldQuality = 0.2*(FL/10) + 0.2*boost*((FL+2)/12) + 0.01` |
| 553 | `chanceForSilverQuality = Math.Min(0.75, chanceForGoldQuality * 2.0)` |
| 555-558 | iridium only when `boost >= 3` and `r < chanceForGoldQuality / 2.0` |
| 559-562 | else gold when `r < chanceForGoldQuality` |
| 563-566 | else silver when `r < chanceForSilverQuality || boost >= 3` |

Because the rolls are sequential on the same stream, the probabilities are
`P_iridium = g/2`, `P_gold = (1-P_iridium)*g`,
`P_silver = (1-P_iridium-P_gold)*(s or 1)`, `P_normal = rest` — the form used by
`quality_distribution`. Model multiplier constants (normal 1.0, silver 1.25,
gold 1.5, iridium 2.0) are the game's sell-price multipliers.

## Harvest quantity — stack and extra units

`Stardew Valley/StardewValley/Crop.cs`, same method:

| Line | Code |
| ---- | ---- |
| 568 | `int numToHarvest = 1;` |
| 571-572 | `minStack = HarvestMinStack`, `maxStack = max(minStack, HarvestMaxStack)` |
| 573-576 | `maxStack += (int)(FarmingLevel * HarvestMaxIncreasePerFarmingLevel)` (C# float→int truncation) |
| 577-580 | uniform roll `r.Next(minStack, maxStack + 1)` only when a bound exceeds 1 |
| 582-588 | `while (r < Math.Min(0.9, ExtraHarvestChance)) numToHarvest++` |

Consequences encoded in `expected_units`: stack mean is
`(min + max_adjusted) / 2`; the extra loop is geometric with mean `p/(1-p)`,
with `p` capped at 0.9 and applied to multi-stack crops as well (blueberry and
cranberry included, despite the wiki's gold/day formula ignoring them);
`p` does not scale with Farming level. The luck double-harvest roll at lines
623-627 is excluded: the model is deterministic and assumes no daily luck.

## Growth acceleration — `HoeDirt.applySpeedIncreases`

`Stardew Valley/StardewValley.TerrainFeatures/HoeDirt.cs`, lines 601-646:

| Line | Code |
| ---- | ---- |
| 607 | `fertilizerSpeedBoost = GetFertilizerSpeedBoost()` |
| 613-618 | `totalDaysOfCropGrowth = sum(phaseDays[0 .. Count-2])` (sentinel excluded) |
| 619-627 | `speedIncrease = fertilizerBoost + (paddy ? 0.25 : 0) + (Agriculturist ? 0.10 : 0)` |
| 628 | `daysToRemove = (int)Math.Ceiling(totalDaysOfCropGrowth * speedIncrease)` |
| 630-645 | up to 3 passes over `phaseDays`; decrement when `(i > 0 || phaseDays[i] > 1) && phaseDays[i] != 99999 && phaseDays[i] > 0`; stop at `daysToRemove == 0` |

`growth_days_with_boost` replicates the loop verbatim, including the three-pass
cap and the rule that phase 0 never drops below 1 while later phases may reach 0
(the stage is skipped). Regrowth is never accelerated: the method only rewrites
`phaseDays`, and `regrow_days` is untouched.

Boost sources — `HoeDirt.GetFertilizerSpeedBoost`, lines 1052-1068:
`(O)465` Speed-Gro `0.10`, `(O)466` Deluxe Speed-Gro `0.25`, `(O)918` Hyper
Speed-Gro `0.33`, otherwise `0`. `Scenario.speed_gro` is Deluxe Speed-Gro.

Quality boost levels — `HoeDirt.GetFertilizerQualityBoostLevel`, lines
1091-1107: `(O)368` Basic `1`, `(O)369` Quality `2`, `(O)919` Deluxe `3`,
otherwise `0`. The wiki's "Normal soil" table is level 0.

## Documented deviations from the game

These are deliberate modeling choices approved in the spec, not code readings:

1. **Quality on multi-item harvests.** The game rolls one quality for the item
   created (line 589-592); the wiki notes that fertilizer affects only one of
   the three blueberries in a stack. The model applies the quality EV to every
   unit, which is the spec's definition and makes multi-stack crops slightly
   optimistic at high fertilizer tiers.
2. **Machine throughput.** Keg/jar/cask time is reported but never limits the
   per-tile metric; unlimited machines are assumed.
3. **Cask aging.** Aging is modeled only for wine (x2 value, 56 cask days);
   beer and pale ale can be aged in game but are not part of the scenario set.
4. **Paddy bonus and luck** are excluded: standard farm outdoor, no daily luck.
