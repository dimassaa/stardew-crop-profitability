// Parity oracle: recompute the twenty sample rows from the browser data pack
// with exactly the arithmetic the dashboard uses, then compare against the
// numbers `scripts.model.simulate` produced. Any drift exits non-zero.
import fs from "node:fs";

const PREFIX = "window.CROP_DATA = ";
const text = fs.readFileSync("dashboard/data.js", "utf8").trim();
if (!text.startsWith(PREFIX)) {
  console.error("data.js does not start with window.CROP_DATA");
  process.exit(1);
}
const pack = JSON.parse(text.slice(PREFIX.length).replace(/;\s*$/, ""));
const sample = JSON.parse(fs.readFileSync("data/processed/metrics_sample.json", "utf8"));

function variant(scenario) {
  if (scenario.speedGro && scenario.agriculturist) return "speed+agri";
  if (scenario.speedGro) return "speed";
  if (scenario.agriculturist) return "agri";
  return "plain";
}

let failures = 0;
for (const row of sample) {
  const sc = row.scenario;
  const sim = pack.sims[`${row.cropId}|${row.season}|${variant(sc)}`];
  const key = [
    row.cropId,
    sc.fertilizer,
    sc.tiller,
    sc.processing,
    sc.artisan
  ].join("|");
  const price = pack.prices[key];
  if (!sim || !price) {
    console.error(`missing sim or price for ${row.cropId} ${row.season}: ${key}`);
    failures += 1;
    continue;
  }
  let revenue = 0;
  for (const harvest of sim.harvests) {
    revenue += harvest.units * price.unitPrice + price.stackBonus;
  }
  let seed = 0;
  for (const cost of sim.seedCosts) seed += cost.amount;
  const net = revenue - seed;
  const netPerDay = net / sim.windowDays;
  const netDelta = Math.abs(net - row.net);
  const perDayDelta = Math.abs(netPerDay - row.netPerDay);
  if (netDelta > 0.01 || perDayDelta > 0.01) {
    console.error(
      `${row.cropId} ${row.season}: python ${row.net}/${row.netPerDay}, ` +
      `js ${net.toFixed(4)}/${netPerDay.toFixed(4)} ` +
      `(delta ${netDelta.toFixed(4)}/${perDayDelta.toFixed(4)})`
    );
    failures += 1;
  }
}

if (failures) {
  console.error(`${failures} parity failure(s)`);
  process.exit(1);
}
console.log(`parity ok: ${sample.length} sample rows`);
