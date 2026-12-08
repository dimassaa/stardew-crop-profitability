/* Offline dashboard: every number comes from window.CROP_DATA.
 * The only arithmetic here is the contract from the plan:
 *   revenue = sum(units * unitPrice + stackBonus) over harvests
 *   net     = revenue - sum(seedCosts)
 * Everything else (growth, quality EV, professions, aging) was precomputed by
 * scripts/export_dashboard.py from the tested Python model. */
(function () {
  "use strict";

  var P = window.CROP_DATA;
  if (!P) {
    document.getElementById("meta-line").textContent =
      "data.js failed to load — open dashboard/index.html next to data.js.";
    return;
  }
  var echarts = window.echarts;
  var byId = {};
  P.crops.forEach(function (c) { byId[c.id] = c; });

  var state = {
    season: "spring",
    mod: "all",
    fertilizer: "deluxe",
    speed: false,
    profession: "none",
    processing: "raw",
    metric: "net"
  };
  var selected = new Set();
  var selectedInitialised = false;
  var lastRanking = [];
  var drillEntry = null;

  var money = new Intl.NumberFormat("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2
  });
  function fmt(n) { return money.format(n); }
  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }
  function seasonLabel(key) {
    return key === "year_round" ? "Year-round" : key.charAt(0).toUpperCase() + key.slice(1);
  }
  function currentScenario() {
    var prof = state.profession;
    return {
      fertilizer: state.fertilizer,
      tiller: prof === "tiller" || prof === "both",
      agriculturist: prof === "agri" || prof === "both",
      processing: state.processing,
      // Processed goods carry the Artisan profession; raw produce does not.
      artisan: state.processing !== "raw"
    };
  }
  function growthVariant(sc) {
    if (state.speed && sc.agriculturist) return "speed+agri";
    if (state.speed) return "speed";
    if (sc.agriculturist) return "agri";
    return "plain";
  }
  function simKey(cropId, season, variant) {
    return cropId + "|" + season + "|" + variant;
  }
  function priceKey(cropId, sc) {
    return [cropId, sc.fertilizer, sc.tiller, sc.processing, sc.artisan].join("|");
  }

  /* One crop under the active filters, or null when it cannot produce.
   * Net mode requires a known seed price; gross mode shows only rows whose
   * seed price is unknown, so the two rankings never mix silently. */
  function evaluate(crop, season, sc, variant, metric) {
    var sim = P.sims[simKey(crop.id, season, variant)];
    if (!sim || !sim.feasible) return null;
    var price = P.prices[priceKey(crop.id, sc)];
    if (!price) return null;
    var revenue = 0;
    sim.harvests.forEach(function (h) {
      revenue += h.units * price.unitPrice + price.stackBonus;
    });
    var seed = 0;
    sim.seedCosts.forEach(function (cost) { seed += cost.amount; });
    if (metric === "net" && crop.seedPrice === null) return null;
    if (metric === "gross" && crop.seedPrice !== null) return null;
    return {
      crop: crop,
      sim: sim,
      price: price,
      revenue: revenue,
      seed: seed,
      net: revenue - seed,
      seedKnown: crop.seedPrice !== null,
      windowDays: sim.windowDays,
      value: (metric === "net" ? revenue - seed : revenue) / sim.windowDays
    };
  }

  function rank(metric) {
    var sc = currentScenario();
    var variant = growthVariant(sc);
    var rows = [];
    P.crops.forEach(function (crop) {
      if (state.mod !== "all" && crop.mod !== state.mod) return;
      var row = evaluate(crop, state.season, sc, variant, metric);
      if (row) rows.push(row);
    });
    rows.sort(function (a, b) { return b.value - a.value; });
    return rows;
  }

  // ---------- meta / KPIs ----------
  function renderMeta() {
    var m = P.meta;
    var v = m.validation;
    document.getElementById("meta-line").textContent =
      "Game " + m.gameVersion + " · SVE " + m.sveVersion + " · " +
      P.crops.length + " crops · wiki gold/day " + v.passed + "/" + v.checked +
      " · " + m.tillableTiles + " tillable tiles";
    document.getElementById("footer").textContent =
      "Offline snapshot " + m.generatedAt + " · ECharts 5.5.1 sha256 " +
      m.echartsSha256.slice(0, 16) + "… · winter-only crops out of window: " +
      (m.gaps.outOfWindow.join(", ") || "none") + " · " +
      m.gaps.missingSeedPrice.length + " crops without a seed price are gross-only.";
  }

  function renderKpis(ranking, netRanking) {
    var best = ranking[0];
    var seasonNet = netRanking[0];
    var artisan = P.artisan.filter(function (row) {
      var crop = byId[row.cropId];
      return state.mod === "all" || (crop && crop.mod === state.mod);
    }).sort(function (a, b) { return b.upliftPerDay - a.upliftPerDay; })[0];
    var cards = [];
    cards.push({
      label: (state.metric === "net" ? "Best net" : "Best gross") + " / day / tile",
      value: best ? fmt(best.value) : "—",
      sub: best ? esc(best.crop.name) + " · " + seasonLabel(state.season) : "No crop fits these filters",
      gold: true
    });
    cards.push({
      label: "Top net / planting / tile",
      value: seasonNet ? fmt(seasonNet.net) : "—",
      sub: seasonNet ? esc(seasonNet.crop.name) + " · " + seasonNet.sim.windowDays + " days" : "No net-ranked crop"
    });
    cards.push({
      label: "Best artisan uplift / day",
      value: artisan ? fmt(artisan.upliftPerDay) : "—",
      sub: artisan ? esc(artisan.name) + " · " + artisan.processing : "No supported product"
    });
    document.getElementById("kpis").innerHTML = cards.map(function (card) {
      return '<div class="kpi"><div class="label">' + card.label +
        '</div><div class="value' + (card.gold ? " gold" : "") + '">' + card.value +
        '</div><div class="sub">' + card.sub + "</div></div>";
    }).join("");
  }

  // ---------- ranking ----------
  function availabilityLabel(crop) {
    return crop.availability.charAt(0).toUpperCase() + crop.availability.slice(1);
  }

  function renderRanking(ranking) {
    var list = document.getElementById("ranking-list");
    var cap = document.getElementById("ranking-caption");
    var note = document.getElementById("ranking-note");
    var sc = currentScenario();
    cap.textContent = seasonLabel(state.season) + " · " +
      (state.fertilizer === "none" ? "no fertilizer" : state.fertilizer + " fertilizer") +
      (state.speed ? " · Deluxe Speed-Gro" : "") +
      (state.profession === "none" ? "" : " · " + state.profession) +
      (state.processing === "raw" ? " · raw" : " · " + state.processing) +
      " · " + (state.metric === "net" ? "net" : "gross") + " per day per tile";
    if (!ranking.length) {
      list.innerHTML = '<p class="rank-empty">No crop matches this filter combination.</p>';
      note.textContent = "";
      return;
    }
    var top = ranking.slice(0, 20);
    var max = top.reduce(function (m, r) { return Math.max(m, Math.abs(r.value)); }, 0.0001);
    list.innerHTML = top.map(function (row, index) {
      var width = Math.max(2, Math.abs(row.value) / max * 100);
      var unknown = row.seedKnown ? "" :
        '<span class="chip warn">seed cost unknown</span>';
      var yearRound = row.crop.yearRound ? '<span class="chip">year-round</span>' : "";
      var windowChip = row.sim.windowDays > 28 ? '<span class="chip">' + row.sim.windowDays + "d</span>" : "";
      return '<div class="rank-row" tabindex="0" role="button" data-id="' + esc(row.crop.id) +
        '" aria-label="' + esc(row.crop.name) + ", " + fmt(row.value) + ' gold per day">' +
        '<input type="checkbox" aria-label="Plot ' + esc(row.crop.name) +
        ' in the timeline"' + (selected.has(row.crop.id) ? " checked" : "") + ">" +
        '<span class="pos">' + (index + 1) + "</span>" +
        '<img src="' + esc(row.crop.icon) + '" alt="" loading="lazy">' +
        '<span class="name">' + esc(row.crop.name) + windowChip + unknown + yearRound + "</span>" +
        '<span class="bar-track"><span class="bar" style="width:' + width.toFixed(1) +
        "%;background:" + (row.value < 0 ? "var(--c2)" : "var(--accent)") + '"></span></span>' +
        '<span class="value">' + fmt(row.value) + "</span></div>";
    }).join("");

    list.querySelectorAll(".rank-row").forEach(function (node) {
      var id = node.getAttribute("data-id");
      node.addEventListener("click", function (event) {
        if (event.target.tagName === "INPUT") return;
        openDrilldown(id);
      });
      node.addEventListener("keydown", function (event) {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          openDrilldown(id);
        }
      });
      var box = node.querySelector("input");
      box.addEventListener("change", function () {
        if (box.checked) {
          if (selected.size >= 5) { box.checked = false; return; }
          selected.add(id);
        } else {
          selected.delete(id);
        }
        renderTimeline(lastRanking);
      });
    });

    if (state.metric === "net") {
      var hidden = P.meta.gaps.missingSeedPrice.filter(function (id) {
        var crop = byId[id];
        return crop && (state.mod === "all" || crop.mod === state.mod);
      }).length;
      note.textContent = hidden + " crops have no seed price in this filter and are excluded from net. " +
        "Switch metric to Gross to rank them with a visible flag.";
    } else {
      note.textContent = "Gross mode lists only crops with an unknown seed cost; " +
        "net-ranked crops are hidden. Switch metric to Net to rank them.";
    }
  }

  // ---------- timeline ----------
  var timelineChart = null;
  function renderTimeline(ranking) {
    if (!echarts) return;
    var el = document.getElementById("timeline-chart");
    if (!timelineChart) timelineChart = echarts.init(el);
    var rows = ranking.filter(function (row) { return selected.has(row.crop.id); }).slice(0, 5);
    var legendHost = document.getElementById("timeline-legend");
    if (!rows.length) {
      legendHost.innerHTML = "";
      timelineChart.clear();
      timelineChart.setOption({
        title: {
          text: "Select up to five crops from the ranking",
          left: "center", top: "middle",
          textStyle: { color: "#6B5B47", fontSize: 13, fontWeight: "normal" }
        }
      }, true);
      return;
    }
    var maxDay = rows.reduce(function (m, row) { return Math.max(m, row.windowDays); }, 28);
    var colors = ["#0072B2", "#D55E00", "#00795A", "#A8577F", "#8C6D1F"];
    legendHost.innerHTML = rows.map(function (row, i) {
      return '<span><span class="swatch" style="background:' + colors[i] +
        '"></span>' + esc(row.crop.name) + "</span>";
    }).join("");
    var series = rows.map(function (row, i) {
      var events = {};
      if (state.metric === "net") {
        row.sim.seedCosts.forEach(function (cost) {
          events[cost.day] = (events[cost.day] || 0) - cost.amount;
        });
      }
      row.sim.harvests.forEach(function (h) {
        events[h.day] = (events[h.day] || 0) +
          h.units * row.price.unitPrice + row.price.stackBonus;
      });
      var data = [];
      var cumulative = 0;
      for (var day = 1; day <= maxDay; day += 1) {
        cumulative += events[day] || 0;
        data.push([day, cumulative]);
      }
      return {
        name: row.crop.name,
        type: "line",
        step: "end",
        symbol: "none",
        lineStyle: { width: 2.4, color: colors[i] },
        itemStyle: { color: colors[i] },
        data: data,
        emphasis: { focus: "series" }
      };
    });
    timelineChart.setOption({
      animation: false,
      color: colors,
      grid: { left: 66, right: 26, top: 14, bottom: 28 },
      tooltip: {
        trigger: "axis",
        backgroundColor: "#FFF9EC",
        borderColor: "#D9CCB4",
        textStyle: { color: "#241A10", fontSize: 12 },
        axisPointer: {
          type: "line",
          lineStyle: { color: "#6B5B47" },
          label: { formatter: function (params) { return "Day " + params.value; } }
        },
        valueFormatter: function (value) { return fmt(value) + " g"; }
      },
      xAxis: {
        type: "value", min: 0, max: maxDay,
        axisLabel: { color: "#6B5B47", fontSize: 11 },
        axisLine: { lineStyle: { color: "#6B5B47" } },
        splitLine: { lineStyle: { color: "#D9CCB4" } }
      },
      yAxis: {
        type: "value",
        axisLabel: { color: "#6B5B47", fontSize: 11 },
        axisLine: { show: false },
        splitLine: { lineStyle: { color: "#D9CCB4" } }
      },
      series: series
    }, true);
  }

  // ---------- quality ----------
  function renderQuality() {
    var fertilizers = ["none", "quality", "deluxe"];
    var labels = { none: "None", quality: "Quality", deluxe: "Deluxe" };
    var tiers = [
      { key: "normal", label: "Normal", color: "var(--q-normal)", icon: "assets/icons/quality_coin.png" },
      { key: "silver", label: "Silver", color: "var(--q-silver)", icon: "assets/icons/quality_silver.png" },
      { key: "gold", label: "Gold", color: "var(--q-gold)", icon: "assets/icons/quality_gold.png" },
      { key: "iridium", label: "Iridium", color: "var(--q-iridium)", icon: "assets/icons/quality_iridium.png" }
    ];
    var bars = document.getElementById("quality-bars");
    bars.innerHTML = fertilizers.map(function (fert) {
      var q = P.quality[fert];
      var segments = tiers.map(function (tier) {
        var pct = q[tier.key] * 100;
        return '<span class="q-seg" title="' + tier.label + " " + pct.toFixed(1) +
          '%" style="width:' + pct.toFixed(1) + "%;background:" + tier.color + '"></span>';
      }).join("");
      var values = tiers.map(function (tier) {
        return tier.label + " " + (q[tier.key] * 100).toFixed(0) + "%";
      }).join(" · ");
      return '<div class="q-row"><span class="q-label">' + labels[fert] + "</span>" +
        '<span class="q-stack">' + segments + "</span>" +
        '<span class="q-ev">×' + q.ev.toFixed(2) + "<small>EV</small></span></div>" +
        '<div class="q-values">' + values + "</div>";
    }).join("");
    document.getElementById("quality-legend").innerHTML = tiers.map(function (tier) {
      return '<span><img src="' + tier.icon + '" alt="">' + tier.label +
        ' <span class="swatch" style="background:' + tier.color + '"></span></span>';
    }).join("");
  }

  // ---------- artisan ROI ----------
  var artisanChart = null;
  function renderArtisan() {
    if (!echarts) return;
    var el = document.getElementById("artisan-chart");
    if (!artisanChart) artisanChart = echarts.init(el);
    var processing = state.processing === "raw" ? "keg" : state.processing;
    var rows = P.artisan.filter(function (row) {
      var crop = byId[row.cropId];
      return row.processing === processing && crop &&
        (state.mod === "all" || crop.mod === state.mod);
    }).sort(function (a, b) { return b.upliftPerDay - a.upliftPerDay; }).slice(0, 10);
    document.getElementById("artisan-caption").textContent =
      (processing === "keg_aged" ? "Keg + cask" : processing === "keg" ? "Keg" : "Preserves jar") +
      " · per item, base prices, no profession bonus. Machine days in the label.";
    if (!rows.length) {
      artisanChart.clear();
      artisanChart.setOption({
        title: {
          text: "No supported product for this filter",
          left: "center", top: "middle",
          textStyle: { color: "#6B5B47", fontSize: 13, fontWeight: "normal" }
        }
      }, true);
      return;
    }
    var categories = rows.map(function (row) { return row.name + " · " + row.machineDays + "d"; }).reverse();
    var raw = rows.map(function (row) { return row.rawValue; }).reverse();
    var processed = rows.map(function (row) { return row.processedValue; }).reverse();
    artisanChart.setOption({
      animation: false,
      grid: { left: 150, right: 74, top: 34, bottom: 24 },
      legend: {
        top: 0, left: 0, itemWidth: 14, itemHeight: 8,
        textStyle: { color: "#241A10", fontSize: 11 },
        data: ["Raw", "Processed"]
      },
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
        backgroundColor: "#FFF9EC",
        borderColor: "#D9CCB4",
        textStyle: { color: "#241A10", fontSize: 12 },
        valueFormatter: function (value) { return fmt(value) + " g / item"; }
      },
      xAxis: {
        type: "value",
        axisLabel: { color: "#6B5B47", fontSize: 11 },
        axisLine: { lineStyle: { color: "#6B5B47" } },
        splitLine: { lineStyle: { color: "#D9CCB4" } }
      },
      yAxis: {
        type: "category", data: categories,
        axisLabel: { color: "#241A10", fontSize: 11 },
        axisLine: { lineStyle: { color: "#6B5B47" } },
        axisTick: { show: false }
      },
      series: [
        {
          name: "Raw", type: "bar", data: raw, barGap: "10%",
          itemStyle: { color: "#0072B2" },
          emphasis: { focus: "series" }
        },
        {
          name: "Processed", type: "bar", data: processed,
          itemStyle: { color: "#00795A" },
          label: {
            show: true, position: "right", color: "#241A10", fontSize: 11,
            fontWeight: 600, formatter: function (p) { return fmt(p.value); }
          },
          emphasis: { focus: "series" }
        }
      ]
    }, true);
  }

  // ---------- heatmap ----------
  function heatNet(entry, day) {
    var sim = entry.sim;
    var shift = day - 1;
    var kept = sim.harvests.filter(function (h) { return h.day + shift <= sim.windowDays; });
    if (!kept.length) return null;
    var revenue = 0;
    kept.forEach(function (h) {
      revenue += h.units * entry.price.unitPrice + entry.price.stackBonus;
    });
    var seedUnit = sim.seedCosts.length ? sim.seedCosts[0].amount : 0;
    // A single-harvest crop buys one seed per cycle that still harvests; a
    // regrow crop paid once and keeps that seed as long as any harvest fits.
    var seed = entry.crop.regrowDays ? seedUnit : seedUnit * kept.length;
    return revenue - seed;
  }

  function renderHeatmap(netRanking) {
    var host = document.getElementById("heatmap");
    var rows = netRanking.slice(0, 15);
    if (!rows.length) {
      host.innerHTML = '<p class="empty-note">No net-ranked crop for this filter.</p>';
      document.getElementById("heat-legend").textContent = "";
      return;
    }
    var grid = rows.map(function (entry) {
      return { entry: entry, cells: [] };
    });
    var values = [];
    grid.forEach(function (row) {
      for (var day = 1; day <= 28; day += 1) {
        var net = heatNet(row.entry, day);
        row.cells.push(net);
        if (net !== null) values.push(net);
      }
    });
    // Quantile buckets keep the 15-row spring view readable: a linear scale is
    // dominated by one high-value crop and paints every other row the same.
    var positive = values.filter(function (value) { return value > 0; })
      .sort(function (a, b) { return a - b; });
    function quantile(p) {
      if (!positive.length) return 0;
      return positive[Math.min(positive.length - 1, Math.floor(positive.length * p))];
    }
    var t1 = quantile(0.25);
    var t2 = quantile(0.5);
    var t3 = quantile(0.75);
    function bucket(net) {
      if (net === null) return "hna";
      if (net < 0) return "hneg";
      if (net <= t1) return "h1";
      if (net <= t2) return "h2";
      if (net <= t3) return "h3";
      return "h4";
    }
    var head = "<tr><th></th>";
    for (var day = 1; day <= 28; day += 1) head += "<th>" + day + "</th>";
    head += "</tr>";
    var body = grid.map(function (row) {
      var cells = row.cells.map(function (net, i) {
        var cls = bucket(net);
        var label = net === null ? "n/a" : "";
        var title = row.entry.crop.name + " · planted day " + (i + 1) + " · " +
          (net === null ? "n/a — no first harvest fits" : fmt(net) + " g net");
        return '<td class="' + cls + '" title="' + esc(title) + '">' + label + "</td>";
      }).join("");
      return '<tr><th class="row-label" title="' + esc(row.entry.crop.name) + '">' +
        '<img src="' + esc(row.entry.crop.icon) + '" alt="" width="16" height="16" ' +
        'style="vertical-align:-3px;margin-right:5px;image-rendering:pixelated">' +
        esc(row.entry.crop.name) + "</th>" + cells + "</tr>";
    }).join("");
    host.innerHTML = '<table class="heat"><thead>' + head + "</thead><tbody>" + body + "</tbody></table>";
    document.getElementById("heat-legend").innerHTML =
      "net per tile: " +
      ["h1", "h2", "h3", "h4"].map(function (cls, i) {
        return '<span class="swatch" style="background:' +
          ["#CFE3EE", "#8FBFD6", "#4F91B5", "#1F5F85"][i] + '"></span>' +
          (i === 0 ? "low" : i === 3 ? "high" : "");
      }).join(" ") +
      ' <span class="swatch" style="background:var(--c2)"></span>negative' +
      ' <span class="swatch" style="background:var(--bg);border:1px dashed var(--grid)"></span>n/a';
  }

  // ---------- drilldown ----------
  function openDrilldown(cropId) {
    var row = lastRanking.filter(function (entry) { return entry.crop.id === cropId; })[0];
    if (!row) return;
    drillEntry = row;
    var crop = row.crop;
    var flags = [];
    if (!row.seedKnown) flags.push('<span class="chip warn">seed cost unknown</span>');
    if (crop.yearRound) flags.push('<span class="chip">year-round</span>');
    if (crop.mod === "sve") flags.push('<span class="chip">single-source SVE</span>');
    if (crop.seasons.length === 1 && crop.seasons[0] === "winter") {
      flags.push('<span class="chip warn">out of window</span>');
    }
    var harvests = row.sim.harvests.length;
    var lastHarvest = harvests ? row.sim.harvests[harvests - 1].day : "—";
    var firstHarvest = harvests ? row.sim.harvests[0].day : "—";
    var seedText = row.seedKnown ? fmt(crop.seedPrice) + " g" : "unknown";
    document.getElementById("drill-body").innerHTML =
      '<div class="drill-head"><img src="' + esc(crop.icon) + '" alt="">' +
      "<div><h3 id=\"drill-title\">" + esc(crop.name) + "</h3>" +
      '<div class="drill-flags">' +
      '<span class="chip badge">' + availabilityLabel(crop) + "</span>" +
      '<span class="chip">' + crop.mod + "</span>" + flags.join("") + "</div></div></div>" +
      '<dl class="drill-grid">' +
      "<div><dt>Net / day</dt><dd>" + fmt(row.value) + " g</dd></div>" +
      "<div><dt>Net / planting</dt><dd>" + fmt(row.net) + " g</dd></div>" +
      "<div><dt>Gross / window</dt><dd>" + fmt(row.revenue) + " g</dd></div>" +
      "<div><dt>Seed cost (total)</dt><dd>" + fmt(row.seed) + " g</dd></div>" +
      "<div><dt>Growth</dt><dd>" + crop.growthDays + " d</dd></div>" +
      "<div><dt>Regrow</dt><dd>" + (crop.regrowDays ? crop.regrowDays + " d" : "—") + "</dd></div>" +
      "<div><dt>Harvests</dt><dd>" + harvests + "</dd></div>" +
      "<div><dt>Window</dt><dd>" + row.windowDays + " d</dd></div>" +
      "<div><dt>Seed price</dt><dd>" + seedText + "</dd></div>" +
      "<div><dt>Sell price</dt><dd>" + fmt(crop.sellPrice) + " g</dd></div>" +
      "<div><dt>Units / harvest</dt><dd>" + crop.baseUnits.toFixed(2) +
      (crop.extraUnits > 0 ? " + " + crop.extraUnits.toFixed(2) : "") + "</dd></div>" +
      "<div><dt>First / last harvest</dt><dd>" + firstHarvest + " / " + lastHarvest + " d</dd></div>" +
      "</dl>" +
      '<p class="provenance">Source · ' + esc(crop.sourceVersion) + "<br>" +
      '<a href="' + esc(crop.sourceUrl) + '" rel="noreferrer" target="_blank">' +
      "Open source snapshot</a></p>";
    var panel = document.getElementById("drilldown");
    panel.hidden = false;
    document.getElementById("drill-close").focus();
  }

  function closeDrilldown() {
    document.getElementById("drilldown").hidden = true;
    drillEntry = null;
  }

  // ---------- wiring ----------
  function readFilters() {
    state.season = document.getElementById("f-season").value;
    state.mod = document.getElementById("f-mod").value;
    state.fertilizer = document.getElementById("f-fert").value;
    state.speed = document.getElementById("f-speed").checked;
    state.profession = document.getElementById("f-prof").value;
    state.processing = document.getElementById("f-proc").value;
    state.metric = document.getElementById("f-metric").value;
  }

  function renderAll() {
    readFilters();
    var ranking = rank(state.metric);
    var netRanking = rank("net");
    lastRanking = ranking;

    var visible = new Set(ranking.map(function (row) { return row.crop.id; }));
    selected.forEach(function (id) { if (!visible.has(id)) selected.delete(id); });
    if (!selectedInitialised || selected.size === 0) {
      ranking.slice(0, 3).forEach(function (row) { selected.add(row.crop.id); });
      selectedInitialised = true;
    }

    renderRanking(ranking);
    renderKpis(ranking, netRanking);
    renderTimeline(ranking);
    renderQuality();
    renderArtisan();
    renderHeatmap(netRanking);
  }

  ["f-season", "f-mod", "f-fert", "f-speed", "f-prof", "f-proc", "f-metric"].forEach(function (id) {
    document.getElementById(id).addEventListener("change", renderAll);
  });
  document.getElementById("drill-close").addEventListener("click", closeDrilldown);
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") closeDrilldown();
  });
  window.addEventListener("resize", function () {
    if (timelineChart) timelineChart.resize();
    if (artisanChart) artisanChart.resize();
  });

  // ---------- planner ----------
  function plannerInput() {
    var profession = document.getElementById("p-prof").value;
    return {
      season: document.getElementById("p-season").value,
      day: document.getElementById("p-day").value,
      budget: document.getElementById("p-gold").value,
      slots: document.getElementById("p-slots").value,
      fertilizer: document.getElementById("p-fert").value,
      speedGro: document.getElementById("p-speed").checked,
      sve: document.getElementById("p-sve").checked,
      processing: document.getElementById("p-proc").value,
      tiller: profession === "tiller" || profession === "both",
      agriculturist: profession === "agri" || profession === "both",
      artisan: document.getElementById("p-artisan").checked
    };
  }

  function cropLabel(crop) {
    return '<span class="crop-cell"><img src="' + esc(crop.icon) + '" alt="" width="18" height="18">' +
      esc(crop.name) + (crop.mod === "sve" ? "<small>SVE</small>" : "") + "</span>";
  }

  function plannerNote(result, input) {
    var parts = [];
    if (result.winter) {
      parts.push("Winter outdoor planting is not modeled. Use the greenhouse or wait for spring.");
    } else if (result.best) {
      parts.push("Seed cost and seed-only budget. Fertilizer and machine costs are not charged.");
      if (input.processing !== "raw") {
        parts.push("Processed mode assumes enough kegs/jars for every harvest.");
      }
      if (result.best.remainingSlots > 0) {
        parts.push(result.best.remainingSlots + " tiles left unused.");
      }
      if (result.best.remainingGold > 0) {
        parts.push(fmt(result.best.remainingGold) + " gold left unspent.");
      }
      if (result.skipped.seedUnknown > 0) {
        parts.push(result.skipped.seedUnknown + " crops excluded: no gold seed price.");
      }
      if (input.sve) {
        parts.push("SVE rows are single-source from the pinned mod repository.");
      }
    } else {
      if (result.skipped.tooExpensive > 0) {
        parts.push(result.skipped.tooExpensive + " crops need more gold than the budget.");
      }
      if (result.skipped.noHarvest > 0) {
        parts.push(result.skipped.noHarvest + " crops cannot mature before the window ends.");
      }
      if (result.skipped.seedUnknown > 0) {
        parts.push(result.skipped.seedUnknown + " crops excluded: no gold seed price.");
      }
      parts.push("Raise the budget or tile count, move the day earlier, or change the processing mode.");
    }
    return parts.join(" ");
  }

  function renderPlanner() {
    if (!window.CropPlanner) return;
    var input = plannerInput();
    var result = window.CropPlanner.plan(P, input);
    document.getElementById("p-artisan").disabled = input.processing === "raw";
    var out = document.getElementById("planner-results");
    document.getElementById("planner-note").textContent = plannerNote(result, input);

    if (result.winter) {
      out.innerHTML = '<div class="p-empty"><strong>Winter: no outdoor planting model.</strong>' +
        "The dataset covers spring, summer, and fall outdoor crops. " +
        "Use the greenhouse or wait for spring.</div>";
      return;
    }
    if (!result.best) {
      out.innerHTML = '<div class="p-empty"><strong>No profitable crop fits these constraints.</strong>' +
        "Try a different date, budget, or processing mode.</div>";
      return;
    }

    var best = result.best;
    var kpis =
      '<div class="p-kpis">' +
        '<div class="p-kpi"><span>Expected net</span><strong class="gold">' + fmt(best.totalNet) +
          '</strong><small>gold after seeds</small></div>' +
        '<div class="p-kpi"><span>Seed cost</span><strong>' + fmt(best.totalCost) +
          '</strong><small>of ' + fmt(input.budget) + "</small></div>" +
        '<div class="p-kpi"><span>Tiles</span><strong>' + best.tiles +
          '</strong><small>of ' + input.slots + "</small></div>" +
        '<div class="p-kpi"><span>ROI</span><strong>' + best.roi.toFixed(2) +
          '×</strong><small>net per seed gold</small></div>' +
      "</div>";

    var rows = best.rows.map(function (row) {
      var share = best.totalNet > 0 ? Math.round(row.totalNet / best.totalNet * 100) : 0;
      return "<tr><td>" + cropLabel(row.crop) +
        '<span class="plan-share"><span style="width:' + share + '%"></span></span></td>' +
        "<td>" + row.tiles + "</td><td>" + fmt(row.totalCost) + "</td>" +
        "<td>" + fmt(row.totalNet) + "</td>" +
        "<td>" + row.harvests + " · " + row.firstHarvest + "–" + row.lastHarvest + " d</td></tr>";
    }).join("");
    var table =
      '<p class="p-section-title">Recommended plan</p>' +
      '<table class="plan-table"><thead><tr><th>Crop</th><th>Tiles</th><th>Seed</th>' +
      "<th>Net</th><th>Harvests</th></tr></thead><tbody>" + rows + "</tbody></table>";

    var alternatives = result.alternatives.slice(0, 5).map(function (row) {
      return "<tr><td>" + cropLabel(row.crop) + "</td>" +
        "<td>" + fmt(row.netPerTile) + "</td><td>" + fmt(row.costPerTile) + "</td>" +
        "<td>" + row.allInTiles + "</td><td>" + fmt(row.allInNet) + "</td>" +
        "<td>" + row.firstHarvest + " d</td></tr>";
    }).join("");
    var altTable = alternatives
      ? '<p class="p-section-title">Best single-crop alternatives</p>' +
        '<table class="alt-table"><thead><tr><th>Crop</th><th>Net / tile</th><th>Seed / tile</th>' +
        "<th>Max tiles</th><th>All-in net</th><th>First</th></tr></thead><tbody>" +
        alternatives + "</tbody></table>"
      : "";

    out.innerHTML = kpis + table + altTable;
  }

  function initPlanner() {
    if (!window.CropPlanner) return;
    document.getElementById("planner-form").addEventListener("submit", function (event) {
      event.preventDefault();
      renderPlanner();
    });
    ["p-season", "p-day", "p-gold", "p-slots", "p-fert", "p-speed", "p-sve",
      "p-proc", "p-prof", "p-artisan"].forEach(function (id) {
      document.getElementById(id).addEventListener("input", renderPlanner);
      document.getElementById(id).addEventListener("change", renderPlanner);
    });
    renderPlanner();
  }

  renderMeta();
  renderAll();
  initPlanner();
})();
