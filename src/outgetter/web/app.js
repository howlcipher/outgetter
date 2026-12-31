"use strict";

const STRATEGY_LABELS = {
  control: "Control (5 SP + 8 RP)",
  treatment_a: "Treatment A (13 Out-Getters)",
  treatment_b: "Treatment B (Hybrid)",
};

const VALID_TABS = ["overview", "demo", "teams", "audit", "ai"];

const PRESETS = {
  default: { budget5d: 85, ssCap: 22, tto3: 1.09, baseFip: 3.85, repFip: 4.65, trials: 50 },
  no_ss: { budget5d: 85, ssCap: 0, tto3: 1.09, baseFip: 3.85, repFip: 4.65, trials: 50 },
  steep_tto: { budget5d: 85, ssCap: 22, tto3: 1.22, baseFip: 3.85, repFip: 4.65, trials: 50 },
  tight_budget: { budget5d: 70, ssCap: 22, tto3: 1.09, baseFip: 3.85, repFip: 4.65, trials: 50 },
};

const state = {
  tab: "overview",
  season: "all",
  mode: "talent_neutral",
  selectedTeam: "DET",
  teamFilter: "",
  glossaryFilter: "",
  bundle: null,
  lastDemo: null,
};

function mulberry32(seed) {
  let a = seed >>> 0;
  return function nextRand() {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function normalFromRand(rand) {
  const u1 = Math.max(1e-7, rand());
  const u2 = rand();
  return Math.sqrt(-2.0 * Math.log(u1)) * Math.cos(2.0 * Math.PI * u2);
}

function negBinFromU(lam, vm, u) {
  if (vm <= 1.0001) {
    let prob = Math.exp(-lam);
    let cdf = prob;
    let k = 0;
    while (u > cdf && k < 15) {
      k += 1;
      prob *= lam / k;
      cdf += prob;
    }
    return k;
  }
  const p = 1.0 / vm;
  const q = 1.0 - p;
  const r = lam / (vm - 1.0);
  let prob = Math.pow(p, r);
  let cdf = prob;
  let k = 0;
  while (u > cdf && k < 15) {
    k += 1;
    prob *= ((r + k - 1.0) / k) * q;
    cdf += prob;
  }
  return k;
}

function buildScheduleOrdinals() {
  const ords = [];
  let day = 0;
  let block = 0;
  while (ords.length < 162) {
    ords.push(day);
    block += 1;
    if (block === 6) {
      day += 2;
      block = 0;
    } else {
      day += 1;
    }
  }
  return ords;
}

function createArm(maxConsec, r3, r5, ssMax, maxOuting, hsThr, hsRest, minAvail) {
  return {
    maxConsec,
    r3,
    r5,
    ssMax,
    maxOuting,
    hsThr,
    hsRest,
    minAvail,
    ilReturn: -100,
    lastDay: -100,
    days: [],
    pitches: [],
    maxInns: [],
    isSS: [],
  };
}

function armAvail(arm, day) {
  if (day < arm.ilReturn) return { ok: false, maxP: 0, ssElig: false, postSS: false, load5: 0 };
  if (arm.days.length > 10) {
    const cutoff = day - 7;
    while (arm.days.length > 0 && arm.days[0] < cutoff) {
      arm.days.shift();
      arm.pitches.shift();
      arm.maxInns.shift();
      arm.isSS.shift();
    }
  }
  const n = arm.days.length;
  if (n > 0 && arm.days[n - 1] === day) {
    return { ok: false, maxP: 0, ssElig: false, postSS: false, load5: 0 };
  }
  let consec = 0;
  let cursor = day - 1;
  for (let i = n - 1; i >= 0 && arm.days[i] === cursor; i -= 1) {
    consec += 1;
    cursor -= 1;
  }
  let load2 = 0;
  let load4 = 0;
  let hasHS = false;
  let hasYest = false;
  let yestSS = false;
  let twoAgo = 0;
  let twoAgoSS = false;
  for (let i = n - 1; i >= 0; i -= 1) {
    const d = arm.days[i];
    if (d < day - 4) break;
    const p = arm.pitches[i];
    load4 += p;
    if (arm.hsRest > 0 && d >= day - arm.hsRest && arm.maxInns[i] >= arm.hsThr) hasHS = true;
    if (d >= day - 2) {
      load2 += p;
      if (d === day - 1) {
        hasYest = true;
        yestSS = arm.isSS[i];
      } else if (d === day - 2) {
        twoAgo += 1;
        twoAgoSS = arm.isSS[i];
      }
    }
  }
  if (consec >= arm.maxConsec || hasHS) {
    return { ok: false, maxP: 0, ssElig: false, postSS: false, load5: load4 };
  }
  const rem5 = arm.r5 - load4;
  if (rem5 < arm.minAvail) return { ok: false, maxP: 0, ssElig: false, postSS: false, load5: load4 };
  let budget = 0;
  let postSS = false;
  if (load2 === 0) {
    budget = Math.min(arm.maxOuting, rem5);
  } else if (!hasYest && twoAgo === 1 && twoAgoSS) {
    budget = Math.min(arm.maxOuting, rem5);
    postSS = true;
  } else if (hasYest && twoAgo === 0 && yestSS) {
    budget = Math.min(arm.ssMax, arm.r3 - load2, rem5);
  } else {
    const rem3 = arm.r3 - load2;
    if (rem3 < arm.minAvail) return { ok: false, maxP: 0, ssElig: false, postSS: false, load5: load4 };
    budget = Math.min(arm.maxOuting, rem3, rem5);
  }
  if (budget < arm.minAvail) return { ok: false, maxP: 0, ssElig: false, postSS: false, load5: load4 };
  const ssElig = arm.ssMax > 0 && load2 === 0 && load4 <= arm.ssMax;
  return { ok: true, maxP: budget, ssElig, postSS, load5: load4 };
}

function recordArm(arm, day, totalP, maxInn, isSS) {
  arm.lastDay = day;
  arm.days.push(day);
  arm.pitches.push(totalP);
  arm.maxInns.push(maxInn);
  arm.isSS.push(isSS);
}

function simulateSingleStaff(isOutgetter, params, ords, rand) {
  const arms = [];
  for (let i = 0; i < 13; i += 1) {
    if (!isOutgetter && i < 5) {
      arms.push(createArm(1, 110, 110, 0, 110, 35, 4, 60));
    } else if (!isOutgetter) {
      arms.push(createArm(2, 45, 65, 0, 35, 25, 1, 12));
    } else {
      arms.push(createArm(2, Math.min(45, params.budget5d), params.budget5d, params.ssCap, 60, 25, 1, 12));
    }
  }
  const ttoMults = [0.9685, 1.031, params.tto3, Math.max(params.tto3, params.tto3 + 0.11)];
  const runsPerInnOff = 4.45 / 9.0;
  const rsConst = 4.45 * 162.0;
  let rotPtr = 0;
  let totalRA = 0;
  let aaaIP = 0;
  let liveSS = 0;
  let tto3Inn = 0;
  let totInn = 0;

  for (let g = 0; g < ords.length; g += 1) {
    const day = ords[g];
    const avail = arms.map((a) => armAvail(a, day));
    const used = new Map();
    const ssUsed = new Map();
    let teamScore = 0;
    let oppScore = 0;
    let cur = -1;
    let budget = 85;
    let pitches = 0;
    let bf = 0;
    let inns = 0;
    let isSSOuting = false;

    const pickArm = (startIdx, endIdx, preferFresh) => {
      let best = -1;
      let bestScore = Infinity;
      for (let i = startIdx; i < endIdx; i += 1) {
        if (used.has(i) || !avail[i].ok) continue;
        const rest = arms[i].lastDay < 0 ? 10 : day - arms[i].lastDay;
        const score = (preferFresh && avail[i].postSS ? -20 : 0) + avail[i].load5 - rest * 4.5;
        if (score < bestScore) {
          bestScore = score;
          best = i;
        }
      }
      return best;
    };

    if (!isOutgetter) {
      const cand = rotPtr % 5;
      rotPtr += 1;
      if (avail[cand].ok) {
        cur = cand;
        budget = Math.min(avail[cand].maxP, 100);
      }
    } else {
      const picked = pickArm(0, 13, true);
      if (picked >= 0) {
        cur = picked;
        budget = Math.min(avail[picked].maxP, 60);
      }
    }

    for (let inn = 1; inn <= 14; inn += 1) {
      if (inn > 9 && teamScore !== oppScore) break;
      const isExtra = inn > 9;
      const offLam = runsPerInnOff * (isExtra ? 2.15 : 1.0);
      teamScore += negBinFromU(offLam, 2.25, rand());
      const diff = Math.abs(teamScore - oppScore);
      const isHL = isExtra || (inn >= 7 && diff <= 2);

      let needSwitch =
        inns > 0 &&
        (pitches + 12 > budget ||
          isExtra ||
          (!isOutgetter && cur >= 0 && cur < 5 && inn >= 7 && pitches >= 92) ||
          (isOutgetter && isSSOuting && inns >= 1) ||
          (isOutgetter && bf >= 18) ||
          (!isOutgetter && cur >= 5 && inns >= 1 && pitches >= 18));
      if (!isOutgetter && inn === 9 && isHL && cur !== 5) needSwitch = true;

      if (needSwitch) {
        pitches = 0;
        bf = 0;
        inns = 0;
        isSSOuting = false;
        if (!isOutgetter) {
          const picked = pickArm(5, 13, false);
          cur = picked;
          budget = picked >= 0 ? Math.min(avail[picked].maxP, 32) : 60;
        } else if (!isHL && params.ssCap > 0 && inn >= 6) {
          let ssPick = -1;
          for (let i = 0; i < 13; i += 1) {
            if (!used.has(i) && avail[i].ok && avail[i].ssElig && avail[i].maxP >= params.ssCap) {
              ssPick = i;
              break;
            }
          }
          if (ssPick >= 0) {
            cur = ssPick;
            budget = params.ssCap;
            isSSOuting = true;
          } else {
            const picked = pickArm(0, 13, true);
            cur = picked;
            budget = picked >= 0 ? Math.min(avail[picked].maxP, 60) : 60;
          }
        } else {
          const picked = pickArm(0, 13, !isHL);
          cur = picked;
          budget = picked >= 0 ? Math.min(avail[picked].maxP, isHL ? 40 : 60) : 60;
        }
      }

      const ttoIdx = Math.min(3, Math.floor(bf / 9));
      if (ttoIdx >= 2) tto3Inn += 1;
      const effFip = cur < 0 ? params.repFip : params.baseFip;
      if (cur < 0) aaaIP += 1;
      const rawP = Math.round(15.35 + 5.2 * normalFromRand(rand));
      let innP = Math.max(8, Math.min(36, rawP));
      if (isSSOuting) innP = Math.min(params.ssCap, Math.max(15, innP));
      const fatMult = pitches >= 80 ? 1.08 : 1.0;
      const extraMult = isExtra ? 2.15 : 1.0;
      const lam = Math.max(0.05, ((effFip * 1.09) / 9.0) * ttoMults[ttoIdx] * fatMult * extraMult);
      const ra = negBinFromU(lam, 2.25, rand());
      oppScore += ra;
      totalRA += ra;
      totInn += 1;
      pitches += innP;
      bf += 3 + ra + (innP >= 14 ? 1 : 0);
      inns += 1;

      if (cur >= 0) {
        const isFirst = !used.has(cur);
        const rec = used.get(cur) || [0, 0];
        rec[0] += innP;
        if (innP > rec[1]) rec[1] = innP;
        used.set(cur, rec);
        if (isFirst) ssUsed.set(cur, isSSOuting);
        if (innP >= 25) ssUsed.set(cur, false);
        if (rand() < 0.0052 * (innP >= 25 ? 1.35 : 1.0)) {
          arms[cur].ilReturn = day + Math.max(12, Math.min(90, Math.round(18 + rand() * 34)));
          pitches = budget + 100;
        }
      }
    }

    used.forEach((rec, idx) => {
      const isSS = Boolean(ssUsed.get(idx)) && rec[0] <= params.ssCap && rec[1] < 25;
      if (isSS) liveSS += 1;
      recordArm(arms[idx], day, rec[0], rec[1], isSS);
    });
  }

  const rsE = Math.pow(rsConst, 1.83);
  const raE = Math.pow(Math.max(totalRA, 1), 1.83);
  const wins = (162.0 * rsE) / (rsE + raE);
  return { wins, totalRA, aaaIP, liveSS, tto3Pct: (tto3Inn * 100) / Math.max(totInn, 1) };
}

function runBrowserDemoSim(params) {
  const t0 = performance.now();
  const ords = buildScheduleOrdinals();
  const deltas = [];
  let sumCtrlW = 0;
  let sumAW = 0;
  let sumAAACtrl = 0;
  let sumAAAA = 0;
  let sumTtoCtrl = 0;
  let sumTtoA = 0;
  let sumSS = 0;
  let aWins = 0;

  for (let t = 0; t < params.trials; t += 1) {
    const seed = 202500 + t * 97;
    const c = simulateSingleStaff(false, params, ords, mulberry32(seed));
    const a = simulateSingleStaff(true, params, ords, mulberry32(seed));
    const d = a.wins - c.wins;
    deltas.push(d);
    sumCtrlW += c.wins;
    sumAW += a.wins;
    sumAAACtrl += c.aaaIP;
    sumAAAA += a.aaaIP;
    sumTtoCtrl += c.tto3Pct;
    sumTtoA += a.tto3Pct;
    sumSS += a.liveSS;
    if (d > 0) aWins += 1;
  }

  const n = params.trials;
  const meanD = deltas.reduce((acc, v) => acc + v, 0) / n;
  const variance = deltas.reduce((acc, v) => acc + Math.pow(v - meanD, 2), 0) / Math.max(1, n - 1);
  const se = Math.sqrt(variance / n);
  return {
    controlWins: sumCtrlW / n,
    treatmentAWins: sumAW / n,
    winDeltaMean: meanD,
    ci95Low: meanD - 1.96 * se,
    ci95High: meanD + 1.96 * se,
    probAWins: aWins / n,
    aaaSaved: (sumAAACtrl - sumAAAA) / n,
    tto3Ctrl: sumTtoCtrl / n,
    tto3A: sumTtoA / n,
    liveSideSessions: sumSS / n,
    pairedDeltas: deltas,
    elapsedMs: Math.round(performance.now() - t0),
  };
}

function escapeHtml(text) {
  return String(text ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function fmt(val, digits = 2) {
  const num = Number(val);
  return Number.isFinite(num) ? num.toFixed(digits) : "—";
}

function isMobileViewport() {
  return typeof window !== "undefined" && window.innerWidth < 640;
}

function shortStrategyLabel(code) {
  if (code === "control") return "Control";
  if (code === "treatment_a") return "Out-Getters";
  if (code === "treatment_b") return "Hybrid";
  return STRATEGY_LABELS[code] || code;
}

function plotlyThemeLayout() {
  const isDark =
    document.documentElement.dataset.theme === "dark" ||
    (!document.documentElement.dataset.theme &&
      window.matchMedia &&
      window.matchMedia("(prefers-color-scheme: dark)").matches);
  const mobile = isMobileViewport();
  return {
    paper_bgcolor: "rgba(0,0,0,0)",
    plot_bgcolor: "rgba(0,0,0,0)",
    font: {
      color: isDark ? "#F1F5F9" : "#0F172A",
      family: "system-ui, sans-serif",
      size: mobile ? 11 : 12,
    },
    margin: mobile ? { t: 18, r: 10, b: 48, l: 42 } : { t: 24, r: 16, b: 48, l: 52 },
    xaxis: { gridcolor: isDark ? "#334155" : "#E2E8F0", automargin: true },
    yaxis: { gridcolor: isDark ? "#334155" : "#E2E8F0", automargin: true },
  };
}

function plotOrFallback(elId, traces, layout) {
  const el = document.getElementById(elId);
  if (!el) return;
  if (typeof window.Plotly === "undefined") {
    el.innerHTML = `<p class="muted">Interactive chart library unavailable offline. All numbers remain accessible in the tables above.</p>`;
    return;
  }
  const mobile = isMobileViewport();
  const base = plotlyThemeLayout();
  const merged = Object.assign({}, base, layout, {
    margin: Object.assign({}, base.margin, layout.margin || {}),
    font: Object.assign({}, base.font, layout.font || {}),
    xaxis: Object.assign({}, base.xaxis, layout.xaxis || {}),
    yaxis: Object.assign({}, base.yaxis, layout.yaxis || {}),
  });
  if (mobile) {
    merged.dragmode = false;
  }
  window.Plotly.react(el, traces, merged, {
    responsive: true,
    displayModeBar: false,
    scrollZoom: false,
  });
}

function showBanner(msg) {
  const el = document.getElementById("status-banner");
  if (!el) return;
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(showBanner._t);
  showBanner._t = setTimeout(() => {
    el.hidden = true;
  }, 3200);
}

function syncUrl() {
  const params = new URLSearchParams();
  if (state.season !== "all") params.set("season", state.season);
  if (state.mode !== "talent_neutral") params.set("mode", state.mode);
  if (state.selectedTeam && state.tab === "teams") params.set("team", state.selectedTeam);
  const qs = params.toString();
  const next = `${window.location.pathname}${qs ? "?" + qs : ""}#${state.tab}`;
  window.history.replaceState(null, "", next);
}

function readInitialUrl() {
  const params = new URLSearchParams(window.location.search);
  const hashTab = window.location.hash.replace("#", "");
  if (VALID_TABS.includes(hashTab)) state.tab = hashTab;
  if (params.get("season")) state.season = params.get("season");
  if (params.get("mode") === "empirical_cohorts") state.mode = "empirical_cohorts";
  if (params.get("team")) state.selectedTeam = params.get("team").toUpperCase();
}

function activateTab(tabName) {
  if (!VALID_TABS.includes(tabName)) return;
  state.tab = tabName;
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    const active = btn.dataset.tab === tabName;
    btn.setAttribute("aria-selected", active ? "true" : "false");
    btn.tabIndex = active ? 0 : -1;
    if (active && typeof btn.scrollIntoView === "function") {
      btn.scrollIntoView({ inline: "nearest", block: "nearest" });
    }
  });
  VALID_TABS.forEach((name) => {
    const panel = document.getElementById(`panel-${name}`);
    if (panel) panel.hidden = name !== tabName;
  });
  syncUrl();
  if (state.bundle) {
    requestAnimationFrame(() => renderTabCharts(tabName));
  }
}

function aggregateStrategies() {
  const isTn = state.mode === "talent_neutral";
  const rows = state.bundle.summaries.filter(
    (r) =>
      Boolean(r.is_talent_neutral) === isTn &&
      (state.season === "all" || String(r.season) === String(state.season)),
  );
  const grouped = {};
  ["control", "treatment_a", "treatment_b"].forEach((code) => {
    const sub = rows.filter((r) => r.strategy === code);
    if (!sub.length) return;
    const avg = (k) => sub.reduce((a, r) => a + Number(r[k] || 0), 0) / sub.length;
    grouped[code] = {
      code,
      label: STRATEGY_LABELS[code] || code,
      payrollM: avg("actual_payroll_usd") / 1e6,
      fip: avg("mean_fip"),
      ra: avg("runs_allowed_mean"),
      wins: avg("pythag_wins_mean"),
      p10: avg("pythag_wins_p10"),
      p50: avg("pythag_wins_p50"),
      p90: avg("pythag_wins_p90"),
      ilDays: avg("il_days_mean"),
      aaaIp: avg("aaa_innings_mean"),
      hlRa9: avg("hl_ra9_7_9"),
      liveSS: avg("live_side_sessions_mean"),
      tto3Pct: avg("tto3_plus_pct"),
      extraInns: avg("extra_innings_mean"),
    };
  });
  return grouped;
}

function renderOverview() {
  const b = state.bundle;
  const rev = b.review || {};
  const pill = document.getElementById("verdict-pill");
  const checks = rev.checks || [];
  const passes = checks.filter((c) => c.status === "PASS").length;
  pill.className = `pill ${rev.verdict === "FALSIFIED" ? "pill-warn" : "pill-pass"}`;
  pill.textContent = `${rev.verdict === "FALSIFIED" ? "!" : "✓"} ${rev.verdict || "REVIEW"} · ${passes}/${checks.length} PASS`;

  const agg = aggregateStrategies();
  const c = agg.control;
  const a = agg.treatment_a;
  const tb = agg.treatment_b;
  if (!c || !a) return;

  const dw = a.wins - c.wins;
  const dAaa = a.aaaIp - c.aaaIp;
  const dTto = a.tto3Pct - c.tto3Pct;
  const scopeLabel = state.season === "all" ? "2022–2026" : state.season;
  const modeLabel = state.mode === "talent_neutral" ? "Equal Talent" : "Real MLB Talent";

  const takeaway = document.getElementById("overview-takeaway");
  if (dw >= 0) {
    takeaway.className = "callout callout-success";
    takeaway.innerHTML = `<strong>Bottom line (${escapeHtml(scopeLabel)}, ${escapeHtml(modeLabel)}):</strong> The 13-arm Out-Getter pool averages <strong>${dw >= 0 ? "+" : ""}${fmt(dw)} wins</strong> ahead of the classic 5-starter + 8-reliever staff (${fmt(a.wins, 1)} vs. ${fmt(c.wins, 1)} wins) at the exact same payroll, cutting 3rd-time-through-the-order innings from <strong>${fmt(c.tto3Pct, 1)}%</strong> to <strong>${fmt(a.tto3Pct, 1)}%</strong> and emergency AAA innings by <strong>${fmt(Math.abs(dAaa), 0)} IP</strong>.`;
  } else {
    takeaway.className = "callout callout-warn";
    takeaway.innerHTML = `<strong>Bottom line (${escapeHtml(scopeLabel)}, ${escapeHtml(modeLabel)}):</strong> The traditional staff leads by <strong>${fmt(Math.abs(dw))} wins</strong> (${fmt(c.wins, 1)} vs. ${fmt(a.wins, 1)}) because real MLB starters carry stronger baseline FIP (${fmt(c.fip)}) than existing swingmen (${fmt(a.fip)}). Switch to <em>Equal Talent</em> to isolate pure pitching strategy.`;
  }

  document.getElementById("overview-kpis").innerHTML = [
    {
      label: "Pool vs. Classic (Wins)",
      tip: "Expected extra wins (or losses) for the 13-arm Out-Getter pool vs. traditional 5 SP + 8 RP.",
      value: `${fmt(a.wins, 1)} W`,
      delta: `${dw >= 0 ? "+" : ""}${fmt(dw)} W`,
      cls: dw >= 0 ? "delta-pos" : "delta-neg",
    },
    {
      label: "Emergency AAA IP Saved",
      tip: "Reduction in minor-league call-up innings needed when active arms are injured or out of rest budget.",
      value: `${fmt(a.aaaIp, 0)} IP`,
      delta: `${dAaa >= 0 ? "+" : ""}${fmt(dAaa, 0)} IP`,
      cls: dAaa <= 0 ? "delta-pos" : "delta-neg",
    },
    {
      label: "TTO3+ Exposure",
      tip: "Share of innings pitched against batters seeing the same pitcher a 3rd+ time.",
      value: `${fmt(a.tto3Pct, 1)}%`,
      delta: `${dTto >= 0 ? "+" : ""}${fmt(dTto, 1)} pp`,
      cls: dTto <= 0 ? "delta-pos" : "delta-neg",
    },
    {
      label: "Hybrid (11 + 2 Closers)",
      tip: "Mean simulated wins for Treatment B keeping 2 dedicated late-inning closers.",
      value: tb ? `${fmt(tb.wins, 1)} W` : "—",
      delta: tb ? `p10–p90: ${fmt(tb.p10, 0)}–${fmt(tb.p90, 0)}` : "",
      cls: "muted",
    },
  ]
    .map(
      (k) => `
      <div class="kpi-card">
        <div class="kpi-label"><span>${escapeHtml(k.label)}</span><button type="button" class="tip-btn" data-tip="${escapeHtml(k.tip)}" aria-label="About ${escapeHtml(k.label)}">?</button></div>
        <div class="kpi-value">${escapeHtml(k.value)}</div>
        <div class="kpi-delta ${k.cls}">${escapeHtml(k.delta)}</div>
      </div>`,
    )
    .join("");

  const list = [c, a, tb].filter(Boolean);
  document.getElementById("compare-mobile-cards").innerHTML = list
    .map(
      (s) => `
      <article class="strat-mini-card">
        <h3>${escapeHtml(s.label)}</h3>
        <dl class="mini-stats">
          <div><dt>Wins</dt><dd>${fmt(s.wins, 1)}</dd></div>
          <div><dt>Runs</dt><dd>${fmt(s.ra, 0)}</dd></div>
          <div><dt>FIP</dt><dd>${fmt(s.fip)}</dd></div>
          <div><dt>AAA IP</dt><dd>${fmt(s.aaaIp, 0)}</dd></div>
          <div><dt>IL Days</dt><dd>${fmt(s.ilDays, 0)}</dd></div>
          <div><dt>TTO3+</dt><dd>${fmt(s.tto3Pct, 1)}%</dd></div>
        </dl>
      </article>`,
    )
    .join("");

  const tips = b.column_tooltips || {};
  const th = (label, tipKey, isNum) =>
    `<th class="${isNum ? "num" : ""}">${escapeHtml(label)} ${tips[tipKey] ? `<button type="button" class="tip-btn" data-tip="${escapeHtml(tips[tipKey])}" aria-label="About ${escapeHtml(label)}">?</button>` : ""}</th>`;
  document.getElementById("compare-table").innerHTML = `
    <thead><tr>
      ${th("Strategy", "Strategy", false)}
      ${th("Payroll", "Payroll ($M)", true)}
      ${th("FIP", "Staff FIP", true)}
      ${th("RA", "Runs Allowed", true)}
      ${th("Wins", "Pythag Wins", true)}
      ${th("p10–p90", "Wins p10", true)}
      ${th("AAA IP", "AAA IP", true)}
      ${th("IL Days", "IL Days", true)}
      ${th("Live SS", "Live Side-Sessions", true)}
      ${th("TTO3+ %", "TTO3+ %", true)}
    </tr></thead>
    <tbody>${list
      .map(
        (s) => `<tr>
        <td><strong>${escapeHtml(s.label)}</strong></td>
        <td class="num">$${fmt(s.payrollM, 1)}M</td>
        <td class="num">${fmt(s.fip)}</td>
        <td class="num">${fmt(s.ra, 1)}</td>
        <td class="num"><strong>${fmt(s.wins, 2)}</strong></td>
        <td class="num">${fmt(s.p10, 1)}–${fmt(s.p90, 1)}</td>
        <td class="num">${fmt(s.aaaIp, 1)}</td>
        <td class="num">${fmt(s.ilDays, 1)}</td>
        <td class="num">${fmt(s.liveSS, 1)}</td>
        <td class="num">${fmt(s.tto3Pct, 2)}%</td>
      </tr>`,
      )
      .join("")}</tbody>`;

  const ce = b.chart_explainers || {};
  document.getElementById("explain-win-dist").textContent = ce.win_distribution || "";
  document.getElementById("explain-season-trend").textContent = ce.season_trend || "";
  if (state.tab === "overview") renderOverviewCharts();
}

function renderOverviewCharts() {
  const b = state.bundle;
  const mobile = isMobileViewport();
  const isTn = state.mode === "talent_neutral";
  const outRows = (b.outcomes_sample || []).filter((r) => Boolean(r.is_talent_neutral) === isTn);
  const colors = { control: "#64748B", treatment_a: "#1D4ED8", treatment_b: "#047857" };
  const boxTraces = ["control", "treatment_a", "treatment_b"].map((code) => ({
    type: "box",
    name: shortStrategyLabel(code),
    y: outRows.filter((r) => r.strategy === code).map((r) => Number(r.pythagorean_wins)),
    marker: { color: colors[code] },
    boxmean: true,
  }));
  plotOrFallback("chart-win-dist", boxTraces, {
    yaxis: { title: "Simulated Wins (2025)" },
    showlegend: false,
  });

  const trendRows = b.summaries.filter((r) => Boolean(r.is_talent_neutral) === isTn);
  const lineTraces = ["control", "treatment_a", "treatment_b"].map((code) => {
    const sub = trendRows
      .filter((r) => r.strategy === code)
      .sort((x, y) => Number(x.season) - Number(y.season));
    return {
      type: "scatter",
      mode: "lines+markers",
      name: mobile ? shortStrategyLabel(code) : STRATEGY_LABELS[code],
      x: sub.map((r) => Number(r.season)),
      y: sub.map((r) => Number(r.pythag_wins_mean)),
      line: { color: colors[code], width: 3 },
      marker: { size: 7 },
    };
  });
  plotOrFallback("chart-season-trend", lineTraces, {
    xaxis: { title: "Season", dtick: 1 },
    yaxis: { title: "Mean Wins" },
    legend: { orientation: "h", y: mobile ? -0.32 : -0.25 },
    margin: mobile ? { t: 18, r: 10, b: 64, l: 42 } : undefined,
  });
}

function renderDemoExplainers() {
  const ce = state.bundle.chart_explainers || {};
  document.getElementById("explain-heat-budget").textContent = ce.heatmap_budget_tto || "";
  document.getElementById("explain-heat-ss").textContent = ce.heatmap_ss_stress || "";
  document.getElementById("explain-elasticity").textContent = ce.payroll_elasticity || "";
}

function renderDemoCharts() {
  const b = state.bundle;
  const mobile = isMobileViewport();
  renderDemoExplainers();

  const makeHeat = (elId, gridName, xTitle, yTitle) => {
    const sub = (b.sensitivity || []).filter((r) => r.grid_name === gridName);
    const xs = Array.from(new Set(sub.map((r) => Number(r.param_x)))).sort((a, b) => a - b);
    const ys = Array.from(new Set(sub.map((r) => Number(r.param_y)))).sort((a, b) => a - b);
    const z = ys.map((y) =>
      xs.map((x) => {
        const hit = sub.find((r) => Number(r.param_x) === x && Number(r.param_y) === y);
        return hit ? Number(hit.win_delta_a_vs_control) : 0;
      }),
    );
    const trace = {
      type: "heatmap",
      x: xs.map(String),
      y: ys.map(String),
      z,
      colorscale: "RdBu",
      zmid: 0,
      text: z.map((row) => row.map((v) => `${v >= 0 ? "+" : ""}${v.toFixed(2)}`)),
      texttemplate: "%{text}",
      colorbar: mobile
        ? {
            title: { text: "ΔW", side: "right", font: { size: 10 } },
            orientation: "h",
            x: 0.5,
            xanchor: "center",
            y: -0.34,
            yanchor: "top",
            thickness: 10,
            len: 0.88,
            tickfont: { size: 10 },
          }
        : { title: "ΔW" },
    };
    if (mobile) {
      trace.textfont = { size: 9 };
    }
    plotOrFallback(elId, [trace], {
      height: mobile ? 340 : undefined,
      xaxis: { title: { text: xTitle, standoff: 8 }, type: "category" },
      yaxis: { title: yTitle, type: "category" },
      margin: mobile ? { t: 16, r: 10, b: 108, l: 46 } : undefined,
    });
  };
  makeHeat("chart-heat-budget", "budget_vs_tto", "5-Day Pitch Budget", "TTO3+ Mult");
  makeHeat("chart-heat-ss", "side_session_vs_stress", "Side-Session Cap", "High-Stress Pitches");

  const elast = b.payroll_elasticity || [];
  const elTraces = [
    { flag: true, name: "Equal Talent", color: "#1D4ED8" },
    { flag: false, name: "Real MLB Talent", color: "#B91C1C" },
  ].map((meta) => {
    const sub = elast
      .filter((r) => Boolean(r.is_talent_neutral) === meta.flag)
      .sort((a, b) => Number(a.payroll_multiplier) - Number(b.payroll_multiplier));
    return {
      type: "scatter",
      mode: "lines+markers",
      name: meta.name,
      x: sub.map((r) => `${Math.round(Number(r.payroll_multiplier) * 100)}%`),
      y: sub.map((r) => Number(r.win_delta_a_vs_control)),
      line: { color: meta.color, width: 3 },
      marker: { size: 8 },
    };
  });
  plotOrFallback("chart-elasticity", elTraces, {
    xaxis: { title: "Payroll Tier (% of MLB Median)" },
    yaxis: { title: "Win Delta (A − Control)", zeroline: true },
    legend: { orientation: "h", y: mobile ? -0.32 : -0.25 },
    margin: mobile ? { t: 18, r: 10, b: 64, l: 42 } : undefined,
  });

  if (state.lastDemo) renderLiveDemoResult(state.lastDemo, true);
}

function readDemoParams() {
  return {
    budget5d: Number(document.getElementById("sim-budget5d").value),
    ssCap: Number(document.getElementById("sim-ss").value),
    tto3: Number(document.getElementById("sim-tto3").value),
    baseFip: Number(document.getElementById("sim-fip").value),
    repFip: Number(document.getElementById("sim-repfip").value),
    trials: Number(document.getElementById("sim-trials").value),
  };
}

function syncDemoSliderOutputs() {
  const p = readDemoParams();
  document.getElementById("val-budget5d").textContent = String(p.budget5d);
  document.getElementById("val-ss").textContent = p.ssCap === 0 ? "Off" : String(p.ssCap);
  document.getElementById("val-tto3").textContent = p.tto3.toFixed(2);
  document.getElementById("val-fip").textContent = p.baseFip.toFixed(2);
  document.getElementById("val-repfip").textContent = p.repFip.toFixed(2);
}

function renderLiveDemoResult(res, renderChart = true) {
  const tk = document.getElementById("demo-takeaway");
  tk.hidden = false;
  tk.className = `callout ${res.winDeltaMean >= 0 ? "callout-success" : "callout-warn"}`;
  tk.innerHTML = `<strong>Live Browser Result (${res.pairedDeltas.length} paired seasons):</strong> Out-Getter pool averages <strong>${res.winDeltaMean >= 0 ? "+" : ""}${fmt(res.winDeltaMean)} wins</strong> (${fmt(res.treatmentAWins, 1)} vs. ${fmt(res.controlWins, 1)}; 95% CI ${fmt(res.ci95Low)} to ${fmt(res.ci95High)} W) and wins in <strong>${fmt(res.probAWins * 100, 0)}%</strong> of trials.`;
  document.getElementById("demo-runtime").textContent = `Simulated locally in ${res.elapsedMs} ms`;
  document.getElementById("demo-kpis").innerHTML = [
    { label: "Win Delta (A − Ctrl)", val: `${res.winDeltaMean >= 0 ? "+" : ""}${fmt(res.winDeltaMean)} W` },
    { label: "P(Out-Getters Win)", val: `${fmt(res.probAWins * 100, 0)}%` },
    { label: "AAA IP Saved", val: `${fmt(res.aaaSaved, 0)} IP` },
    { label: "Live Side-Sessions", val: `${fmt(res.liveSideSessions, 1)}` },
  ]
    .map(
      (k) => `<div class="kpi-card"><div class="kpi-label">${escapeHtml(k.label)}</div><div class="kpi-value">${escapeHtml(k.val)}</div></div>`,
    )
    .join("");

  if (!renderChart) return;
  plotOrFallback(
    "chart-demo-deltas",
    [
      {
        type: "histogram",
        x: res.pairedDeltas,
        marker: { color: "#1D4ED8" },
        nbinsx: 16,
      },
    ],
    {
      xaxis: { title: "Paired Win Delta (Out-Getters − Classic)", zeroline: true },
      yaxis: { title: "Simulated Seasons" },
      shapes: [
        { type: "line", x0: 0, x1: 0, y0: 0, y1: 1, yref: "paper", line: { color: "#B91C1C", dash: "dash", width: 2 } },
      ],
    },
  );
}

function renderTeams() {
  const b = state.bundle;
  const rows = b.team_replay || [];
  if (!rows.length) return;
  const rsum = (b.teams && b.teams.replay_summary) || {};
  document.getElementById("teams-kpis").innerHTML = [
    { label: "MLB Clubs Gaining Wins", val: `${rsum.teams_gaining_wins || 0} / ${rsum.teams_evaluated || rows.length}` },
    { label: "Mean Same-Roster ΔW", val: `${Number(rsum.mean_win_delta || 0) >= 0 ? "+" : ""}${fmt(rsum.mean_win_delta)} W` },
    { label: "Top Gainer", val: rsum.max_gainer ? `${rsum.max_gainer.team_abbr} (+${fmt(rsum.max_gainer.win_delta)})` : "—" },
  ]
    .map((k) => `<div class="kpi-card"><div class="kpi-label">${escapeHtml(k.label)}</div><div class="kpi-value">${escapeHtml(k.val)}</div></div>`)
    .join("");

  const select = document.getElementById("team-select");
  if (!select.options.length) {
    rows
      .slice()
      .sort((x, y) => String(x.team_abbr).localeCompare(String(y.team_abbr)))
      .forEach((r) => {
        const opt = document.createElement("option");
        opt.value = r.team_abbr;
        opt.textContent = `${r.team_abbr} — ${r.team_name}`;
        select.appendChild(opt);
      });
  }
  if (rows.some((r) => r.team_abbr === state.selectedTeam)) {
    select.value = state.selectedTeam;
  } else {
    state.selectedTeam = rows[0].team_abbr;
    select.value = state.selectedTeam;
  }

  const picked = rows.find((r) => r.team_abbr === state.selectedTeam) || rows[0];
  const dw = Number(picked.win_delta_a_vs_control);
  const card = document.getElementById("selected-team-card");
  card.className = `callout ${dw >= 0 ? "callout-success" : "callout-warn"}`;
  card.innerHTML = `<strong>${escapeHtml(picked.team_name)} (${escapeHtml(picked.team_abbr)})</strong> · Payroll: <strong>$${fmt(picked.roster_payroll_m, 1)}M</strong> · Mean FIP: <strong>${fmt(picked.roster_mean_fip)}</strong><br>Control: <strong>${fmt(picked.control_wins, 1)} W</strong> → Out-Getter Pool: <strong>${fmt(picked.treatment_a_wins, 1)} W</strong> (<strong>${dw >= 0 ? "+" : ""}${fmt(dw)} W</strong>, beats Control in <strong>${fmt(Number(picked.prob_a_beats_control) * 100, 0)}%</strong> of paired seasons).`;

  const q = state.teamFilter.trim().toLowerCase();
  const filtered = q
    ? rows.filter(
        (r) =>
          String(r.team_abbr).toLowerCase().includes(q) ||
          String(r.team_name).toLowerCase().includes(q),
      )
    : rows;
  document.getElementById("teams-mobile-cards").innerHTML = filtered
    .map((r) => {
      const delta = Number(r.win_delta_a_vs_control);
      return `
      <article class="strat-mini-card">
        <h3><strong>${escapeHtml(r.team_abbr)}</strong> · ${escapeHtml(r.team_name)}</h3>
        <dl class="mini-stats">
          <div><dt>Payroll</dt><dd>$${fmt(r.roster_payroll_m, 1)}M</dd></div>
          <div><dt>FIP</dt><dd>${fmt(r.roster_mean_fip)}</dd></div>
          <div><dt>P(Win)</dt><dd>${fmt(Number(r.prob_a_beats_control) * 100, 0)}%</dd></div>
          <div><dt>Control W</dt><dd>${fmt(r.control_wins, 1)}</dd></div>
          <div><dt>Pool W</dt><dd>${fmt(r.treatment_a_wins, 1)}</dd></div>
          <div><dt>ΔW</dt><dd class="${delta >= 0 ? "delta-pos" : "delta-neg"}">${delta >= 0 ? "+" : ""}${fmt(delta)}</dd></div>
        </dl>
      </article>`;
    })
    .join("");
  document.getElementById("teams-table").innerHTML = `
    <thead><tr><th>Club</th><th class="num">Payroll</th><th class="num">FIP</th><th class="num">Control W</th><th class="num">Pool W</th><th class="num">ΔW</th><th class="num">P(Win)</th></tr></thead>
    <tbody>${filtered
      .map(
        (r) => `<tr>
        <td><strong>${escapeHtml(r.team_abbr)}</strong> · ${escapeHtml(r.team_name)}</td>
        <td class="num">$${fmt(r.roster_payroll_m, 1)}M</td>
        <td class="num">${fmt(r.roster_mean_fip)}</td>
        <td class="num">${fmt(r.control_wins, 1)}</td>
        <td class="num">${fmt(r.treatment_a_wins, 1)}</td>
        <td class="num ${Number(r.win_delta_a_vs_control) >= 0 ? "delta-pos" : "delta-neg"}"><strong>${Number(r.win_delta_a_vs_control) >= 0 ? "+" : ""}${fmt(r.win_delta_a_vs_control)}</strong></td>
        <td class="num">${fmt(Number(r.prob_a_beats_control) * 100, 0)}%</td>
      </tr>`,
      )
      .join("")}</tbody>`;
  document.getElementById("explain-teams").textContent = (b.chart_explainers || {}).team_replay || "";
  if (state.tab === "teams") renderTeamChart();
}

function renderTeamChart() {
  const mobile = isMobileViewport();
  const rows = (state.bundle.team_replay || [])
    .slice()
    .sort((a, b) => Number(a.win_delta_a_vs_control) - Number(b.win_delta_a_vs_control));
  plotOrFallback(
    "chart-teams",
    [
      {
        type: "bar",
        orientation: "h",
        y: rows.map((r) => r.team_abbr),
        x: rows.map((r) => Number(r.win_delta_a_vs_control)),
        marker: {
          color: rows.map((r) =>
            r.team_abbr === state.selectedTeam
              ? "#047857"
              : Number(r.win_delta_a_vs_control) >= 0
                ? "#1D4ED8"
                : "#B91C1C",
          ),
        },
        hovertext: rows.map((r) => `${r.team_name}: ${Number(r.win_delta_a_vs_control) >= 0 ? "+" : ""}${fmt(r.win_delta_a_vs_control)} W`),
        hoverinfo: "text",
      },
    ],
    {
      height: mobile ? 620 : 680,
      font: mobile ? { size: 10 } : undefined,
      xaxis: { title: "Win Delta (Same 13 Pitchers)", zeroline: true },
      margin: mobile ? { t: 16, r: 12, b: 44, l: 42 } : { t: 20, r: 20, b: 48, l: 56 },
    },
  );
}

function renderAuditAndGlossary() {
  const b = state.bundle;
  const rev = b.review || {};
  document.getElementById("review-verdict-box").innerHTML = `<strong>Overall Verdict:</strong> <code>${escapeHtml(rev.verdict || "UNKNOWN")}</code> · Scope: <strong>${escapeHtml(rev.scope || "2022–2026")}</strong>`;
  document.getElementById("review-checks-list").innerHTML = (rev.checks || [])
    .map(
      (c) => `
      <div class="check-item">
        <span class="pill ${c.status === "PASS" ? "pill-pass" : "pill-warn"}">${c.status === "PASS" ? "✓ PASS" : "! WARN"}</span>
        <div><strong>${escapeHtml(c.name)}</strong><br><span class="muted">${escapeHtml(c.detail)}</span></div>
      </div>`,
    )
    .join("");

  document.getElementById("audit-table").innerHTML = `
    <thead><tr><th>Year</th><th>Mode</th><th class="num">MLB RA</th><th class="num">Sim RA</th><th class="num">MLB Ex</th><th class="num">Sim Ex</th></tr></thead>
    <tbody>${(b.calibration_audit || [])
      .map(
        (r) => `<tr>
        <td>${escapeHtml(r.season)}</td>
        <td>${r.mode === "talent_neutral" ? "Equal Talent" : "Real MLB"}</td>
        <td class="num">${fmt(r.mlb_team_ra_mean, 1)}</td>
        <td class="num">${fmt(r.sim_control_ra_mean, 1)}</td>
        <td class="num">${fmt(r.mlb_extra_innings_per_162, 1)}</td>
        <td class="num">${fmt(r.sim_control_extra_innings, 1)}</td>
      </tr>`,
      )
      .join("")}</tbody>`;

  const bootTn = (b.brief_talent_neutral && b.brief_talent_neutral.roster_bootstrap_summary) || {};
  const bootEmp = (b.brief_empirical && b.brief_empirical.roster_bootstrap_summary) || {};
  document.getElementById("bootstrap-summary").innerHTML = [
    { label: "Equal Talent (15 rosters)", val: `${fmt(Number(bootTn.share_rosters_favoring_a || 0) * 100, 0)}% +`, sub: `Mean +${fmt(bootTn.win_delta_a_mean)} W` },
    { label: "Real MLB (15 rosters)", val: `${fmt(Number(bootEmp.share_rosters_favoring_a || 0) * 100, 0)}% +`, sub: `Mean ${fmt(bootEmp.win_delta_a_mean)} W` },
  ]
    .map((k) => `<div class="kpi-card"><div class="kpi-label">${escapeHtml(k.label)}</div><div class="kpi-value">${escapeHtml(k.val)}</div><div class="kpi-delta muted">${escapeHtml(k.sub)}</div></div>`)
    .join("");

  document.getElementById("il-table").innerHTML = `
    <thead><tr><th>Cohort</th><th>Method</th><th class="num">Stints/100 IP</th><th class="num">Days/100 IP</th></tr></thead>
    <tbody>${(b.il_compare || [])
      .map(
        (r) => `<tr>
        <td>${escapeHtml(r.cohort)}</td>
        <td>${r.rate_method === "prior_season_lagged" ? "Lagged (t-1)" : "Same-year"}</td>
        <td class="num">${fmt(r.il_stints_per_100_ip)}</td>
        <td class="num">${fmt(r.il_days_per_100_ip, 1)}</td>
      </tr>`,
      )
      .join("")}</tbody>`;

  document.getElementById("explain-daily-trace").textContent = (b.chart_explainers || {}).daily_trace || "";
  renderGlossary();
  if (state.tab === "audit") renderDailyTraceChart();
}

function renderDailyTraceChart() {
  const mobile = isMobileViewport();
  const rows = state.bundle.daily_trace || [];
  const colors = { control: "#64748B", treatment_a: "#1D4ED8", treatment_b: "#047857" };
  const traces = ["control", "treatment_a", "treatment_b"].map((code) => {
    const sub = rows
      .filter((r) => r.strategy === code)
      .sort((a, b) => Number(a.game_num) - Number(b.game_num));
    return {
      type: "scatter",
      mode: "lines",
      name: mobile ? shortStrategyLabel(code) : STRATEGY_LABELS[code],
      x: sub.map((r) => Number(r.game_num)),
      y: sub.map((r) => Number(r.cumulative_aaa_innings)),
      line: { color: colors[code], width: 2.5 },
    };
  });
  plotOrFallback("chart-daily-trace", traces, {
    xaxis: { title: "Game Number (1–162)" },
    yaxis: { title: "Cumulative AAA IP" },
    legend: { orientation: "h", y: mobile ? -0.32 : -0.25 },
    margin: mobile ? { t: 18, r: 10, b: 64, l: 42 } : undefined,
  });
}

function renderGlossary() {
  const gl = state.bundle.glossary || {};
  const q = state.glossaryFilter.trim().toLowerCase();
  const entries = Object.values(gl).filter(
    (e) =>
      !q ||
      String(e.term).toLowerCase().includes(q) ||
      String(e.plain_english).toLowerCase().includes(q),
  );
  document.getElementById("glossary-grid").innerHTML = entries
    .map(
      (e) => `
      <article class="glossary-card">
        <h3>${escapeHtml(e.term)}</h3>
        <p>${escapeHtml(e.plain_english)}</p>
        <p><strong>Why it matters:</strong> ${escapeHtml(e.why_it_matters)}</p>
      </article>`,
    )
    .join("");
}

function renderAiTab() {
  const base = state.bundle.meta.site_url;
  const prompt = [
    "Review the outgetter MLB pitching-staff simulation evidence using these public JSON endpoints:",
    `- Evidence scorecard: ${base}api/v1/review.json`,
    `- 2022-2026 Talent-Neutral brief: ${base}api/v1/brief.json`,
    `- 2022-2026 Empirical cohorts brief: ${base}api/v1/brief-empirical.json`,
    `- 30-team 2025 same-roster replay: ${base}api/v1/teams.json`,
    `- OpenAPI 3.1 spec: ${base}openapi.json`,
    "",
    "Compare Equal Talent vs. Real MLB selection bias, verify MLB realism audit diffs, cite paired 95% confidence intervals, and give an honest recommendation with caveats.",
  ].join("\n");
  document.getElementById("ai-prompt-preview").textContent = prompt;

  const eps = [
    { name: "Capabilities & Glossary", path: "api/v1/capabilities.json", schema: "outgetter.capabilities/v1" },
    { name: "Talent-Neutral Brief", path: "api/v1/brief.json", schema: "outgetter.summary/v1" },
    { name: "Empirical Cohorts Brief", path: "api/v1/brief-empirical.json", schema: "outgetter.summary/v1" },
    { name: "Evidence Scorecard Review", path: "api/v1/review.json", schema: "outgetter.review/v1" },
    { name: "30-Team 2025 Replay", path: "api/v1/teams.json", schema: "outgetter.teams/v1" },
    { name: "OpenAPI 3.1 Spec", path: "openapi.json", schema: "openapi 3.1.0" },
  ];
  document.getElementById("endpoint-grid").innerHTML = eps
    .map(
      (ep) => `
      <div class="endpoint-card">
        <strong>${escapeHtml(ep.name)}</strong>
        <span class="muted">${escapeHtml(ep.schema)}</span>
        <a href="./${escapeHtml(ep.path)}" target="_blank" rel="noopener noreferrer">${escapeHtml(base + ep.path)}</a>
      </div>`,
    )
    .join("");
}

function renderTabCharts(tabName) {
  if (tabName === "overview") renderOverviewCharts();
  else if (tabName === "demo") renderDemoCharts();
  else if (tabName === "teams") renderTeamChart();
  else if (tabName === "audit") renderDailyTraceChart();
}

function setupTooltips() {
  const pop = document.getElementById("tooltip-popover");
  let activeBtn = null;

  const hide = () => {
    pop.hidden = true;
    activeBtn = null;
  };

  document.addEventListener("click", (ev) => {
    const btn = ev.target.closest(".tip-btn");
    if (!btn) {
      if (!ev.target.closest("#tooltip-popover")) hide();
      return;
    }
    ev.stopPropagation();
    if (activeBtn === btn && !pop.hidden) {
      hide();
      return;
    }
    activeBtn = btn;
    pop.textContent = btn.dataset.tip || "";
    pop.style.visibility = "hidden";
    pop.hidden = false;
    const rect = btn.getBoundingClientRect();
    const maxLeft = Math.max(12, window.innerWidth - pop.offsetWidth - 12);
    const left = Math.min(Math.max(12, rect.left), maxLeft);
    let top = rect.bottom + 8;
    if (top + pop.offsetHeight > window.innerHeight - 12) {
      top = rect.top - pop.offsetHeight - 8;
    }
    top = Math.max(12, top);
    pop.style.left = `${left}px`;
    pop.style.top = `${top}px`;
    pop.style.visibility = "visible";
  });

  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") hide();
  });

  window.addEventListener("scroll", hide, { passive: true });
}

function setupEvents() {
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => activateTab(btn.dataset.tab));
    btn.addEventListener("keydown", (ev) => {
      const idx = VALID_TABS.indexOf(btn.dataset.tab);
      if (ev.key === "ArrowRight") activateTab(VALID_TABS[(idx + 1) % VALID_TABS.length]);
      else if (ev.key === "ArrowLeft") activateTab(VALID_TABS[(idx - 1 + VALID_TABS.length) % VALID_TABS.length]);
      else if (ev.key === "Home") activateTab(VALID_TABS[0]);
      else if (ev.key === "End") activateTab(VALID_TABS[VALID_TABS.length - 1]);
    });
  });

  document.querySelectorAll("[data-jump-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      activateTab(btn.dataset.jumpTab);
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  });

  document.getElementById("overview-season").addEventListener("change", (ev) => {
    state.season = ev.target.value;
    syncUrl();
    renderOverview();
  });

  document.querySelectorAll(".seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.mode = btn.dataset.mode;
      document.querySelectorAll(".seg-btn").forEach((b) => {
        const active = b === btn;
        b.classList.toggle("active", active);
        b.setAttribute("aria-pressed", active ? "true" : "false");
      });
      syncUrl();
      renderOverview();
    });
  });

  ["sim-budget5d", "sim-ss", "sim-tto3", "sim-fip", "sim-repfip"].forEach((id) => {
    document.getElementById(id).addEventListener("input", syncDemoSliderOutputs);
  });

  document.querySelectorAll(".chip-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const p = PRESETS[btn.dataset.preset];
      if (!p) return;
      document.getElementById("sim-budget5d").value = String(p.budget5d);
      document.getElementById("sim-ss").value = String(p.ssCap);
      document.getElementById("sim-tto3").value = String(p.tto3);
      document.getElementById("sim-fip").value = String(p.baseFip);
      document.getElementById("sim-repfip").value = String(p.repFip);
      document.getElementById("sim-trials").value = String(p.trials);
      syncDemoSliderOutputs();
      state.lastDemo = runBrowserDemoSim(readDemoParams());
      renderLiveDemoResult(state.lastDemo);
    });
  });

  document.getElementById("run-demo-btn").addEventListener("click", () => {
    state.lastDemo = runBrowserDemoSim(readDemoParams());
    renderLiveDemoResult(state.lastDemo);
  });

  document.getElementById("team-select").addEventListener("change", (ev) => {
    state.selectedTeam = ev.target.value;
    syncUrl();
    renderTeams();
  });

  document.getElementById("team-search").addEventListener("input", (ev) => {
    state.teamFilter = ev.target.value;
    renderTeams();
  });

  document.getElementById("glossary-search").addEventListener("input", (ev) => {
    state.glossaryFilter = ev.target.value;
    renderGlossary();
  });

  document.getElementById("copy-team-link").addEventListener("click", async () => {
    syncUrl();
    try {
      await navigator.clipboard.writeText(window.location.href);
      showBanner(`Copied link for ${state.selectedTeam}.`);
    } catch {
      showBanner("Link updated in your address bar.");
    }
  });

  document.getElementById("copy-ai-prompt").addEventListener("click", async () => {
    const txt = document.getElementById("ai-prompt-preview").textContent || "";
    try {
      await navigator.clipboard.writeText(txt);
      showBanner("Copied AI review prompt to clipboard.");
    } catch {
      showBanner("Select and copy the prompt text below.");
    }
  });

  document.getElementById("share-btn").addEventListener("click", async () => {
    syncUrl();
    const shareData = {
      title: "outgetter — MLB Pitching-Staff Simulator",
      text: "Explore the 13-arm Out-Getter pool vs. classic 5 SP + 8 RP MLB simulator.",
      url: window.location.href,
    };
    if (navigator.share) {
      try {
        await navigator.share(shareData);
        return;
      } catch {
        /* fallback to clipboard */
      }
    }
    try {
      await navigator.clipboard.writeText(window.location.href);
      showBanner("Shareable link copied to clipboard.");
    } catch {
      showBanner("Copy the URL from your browser address bar to share.");
    }
  });

  document.getElementById("theme-btn").addEventListener("click", () => {
    const cur = document.documentElement.dataset.theme;
    const next = cur === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try {
      localStorage.setItem("outgetter_theme", next);
    } catch {
      /* ignore storage errors */
    }
    if (state.bundle) renderTabCharts(state.tab);
  });

  setupTooltips();

  let resizeTimer = null;
  let lastWidth = window.innerWidth;
  window.addEventListener("resize", () => {
    if (window.innerWidth === lastWidth) return;
    lastWidth = window.innerWidth;
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      if (state.bundle) renderTabCharts(state.tab);
    }, 150);
  });
}

async function init() {
  try {
    const savedTheme = localStorage.getItem("outgetter_theme");
    if (savedTheme === "dark" || savedTheme === "light") {
      document.documentElement.dataset.theme = savedTheme;
    }
  } catch {
    /* ignore storage errors */
  }
  readInitialUrl();
  setupEvents();
  syncDemoSliderOutputs();

  try {
    const resp = await fetch("./data/site_bundle.json", { cache: "no-store" });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    state.bundle = await resp.json();
  } catch (err) {
    document.getElementById("loading-state").innerHTML =
      `<p class="delta-neg">Failed to load site data (${escapeHtml(err.message)}). Run <code>outgetter-site</code> and serve over HTTP.</p>`;
    return;
  }

  const seasons = Array.from(new Set(state.bundle.summaries.map((r) => String(r.season)))).sort();
  const sel = document.getElementById("overview-season");
  seasons.forEach((yr) => {
    const opt = document.createElement("option");
    opt.value = yr;
    opt.textContent = yr;
    sel.appendChild(opt);
  });
  if (seasons.includes(state.season)) sel.value = state.season;
  else state.season = "all";

  document.querySelectorAll(".seg-btn").forEach((b) => {
    const active = b.dataset.mode === state.mode;
    b.classList.toggle("active", active);
    b.setAttribute("aria-pressed", active ? "true" : "false");
  });

  document.getElementById("footer-meta").textContent =
    `outgetter v${state.bundle.meta.version} • Built from committed 2022–2026 demo artifacts (${state.bundle.meta.generated_at_utc})`;

  document.getElementById("loading-state").hidden = true;
  renderDemoExplainers();
  state.lastDemo = runBrowserDemoSim(readDemoParams());
  renderLiveDemoResult(state.lastDemo, false);
  state.tab = state.tab || "overview";
  const initialTab = state.tab;
  state.tab = "";
  renderOverview();
  renderTeams();
  renderAuditAndGlossary();
  renderAiTab();
  activateTab(initialTab);
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { runBrowserDemoSim, negBinFromU, buildScheduleOrdinals };
}

if (typeof window !== "undefined") {
  window.addEventListener("DOMContentLoaded", init);
}
