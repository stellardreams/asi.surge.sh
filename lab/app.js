(() => {
  "use strict";

  const state = {
    environments: null,
    archives: {},
    activeInvention: "manna-vault-119",
    activeProfile: "arctic_permafrost",
    activePreset: "lunar_0.16g",
    generation: 0,
    liveCandidatesByKey: {},
    selectedCandidateId: null,
    qualifiedOnly: false,
    canvasPoints: [],
  };

  const PARAM_BOUNDS = {
    vault_length_m: [8.0, 32.0],
    inner_radius_m: [2.2, 6.8],
    rammed_earth_thickness_m: [0.35, 1.2],
    adobe_vault_thickness_m: [0.15, 0.55],
    regolith_shield_thickness_m: [0.0, 3.2],
    insulation_thickness_m: [0.05, 0.45],
    portal_area_m2: [3.5, 22.0],
    aeroponic_towers: [8, 84],
    aeroponic_tiers: [3, 8],
    seal_stages: [1, 4],
    buttress_pitch_m: [2.0, 6.0],
    geopolymer_binder_pct: [6.0, 22.0],
  };

  const MATERIALS = {
    primary_shell: [
      "stabilized_permafrost_earth",
      "geopolymer_rammed_earth",
      "sintered_regolith_basalt",
    ],
    inner_liner: [
      "adobe_cob_vault",
      "geopolymer_shotcrete_liner",
      "sintered_regolith_liner",
    ],
    insulation: ["foam_glass_regolith", "aerogel_composite", "mli_regolith_blanket"],
    seal_system: ["epdm_single_lip", "fvmq_ptfe_eptfe", "ptfe_mos2_labyrinth"],
  };

  function getArchiveKey() {
    if (state.activeProfile === "lunar_martian") {
      return state.activePreset;
    }
    return state.activeProfile;
  }

  function getActiveEnvironment() {
    if (!state.environments) return null;
    const base = state.environments.profiles[state.activeProfile];
    if (!base) return null;
    if (state.activeProfile === "lunar_martian" && base.variants && base.variants[state.activePreset]) {
      const v = base.variants[state.activePreset];
      return {
        ...base,
        name: v.name || base.name,
        body_preset: v.body_preset || state.activePreset,
        description: v.description || base.description,
        regime: v.regime || base.regime,
        survival_thresholds: v.survival_thresholds || base.survival_thresholds,
      };
    }
    return base;
  }

  function getActiveCandidates() {
    const key = `${state.activeInvention}:${getArchiveKey()}`;
    if (state.liveCandidatesByKey[key]) {
      return state.liveCandidatesByKey[key];
    }
    const arch = state.archives[state.activeInvention];
    const pkey = getArchiveKey();
    if (!arch || !arch.profiles || !arch.profiles[pkey]) {
      return [];
    }
    return arch.profiles[pkey].candidates || [];
  }

  function getFunctionalScore(fitness) {
    const fo = fitness.objectives.functional_output;
    return fo.crop_yield_kg_yr ?? fo.payload_kg ?? fo.score ?? 0;
  }

  function clamp(val, lo, hi) {
    return Math.min(hi, Math.max(lo, val));
  }

  function round6(val) {
    return Math.round(val * 1e6) / 1e6;
  }

  function round4(val) {
    return Math.round(val * 1e4) / 1e4;
  }

  function round2(val) {
    return Math.round(val * 100) / 100;
  }

  function evaluateAnalytical(genome, env) {
    const p = genome.parameters;
    const r = env.regime;
    const t = env.survival_thresholds;

    const shellRho = genome.materials.primary_shell === "sintered_regolith_basalt" ? 2150 : 1950;
    const totalWall = p.rammed_earth_thickness_m + p.adobe_vault_thickness_m + p.regolith_shield_thickness_m;
    const arealDensityGcm2 = (totalWall * shellRho) / 10.0;

    const archSpan = 2.0 * p.inner_radius_m;
    const archVolume = Math.PI * ((p.inner_radius_m + totalWall) ** 2 - p.inner_radius_m ** 2) * 0.5 * p.vault_length_m;
    const massKg = archVolume * shellRho;
    const embodiedEnergyMj = massKg * (0.95 + 0.045 * p.geopolymer_binder_pct);

    const overburdenKpa = r.snow_overburden_kpa + (totalWall * shellRho * r.gravity_m_s2) / 1000.0;
    const bearingKpa = overburdenKpa / Math.max(0.8, 1.0 + 0.45 * p.rammed_earth_thickness_m);
    const bearingFos = t.max_bearing_pressure_kpa / Math.max(1.0, bearingKpa);
    const archFos = (18.0 * (p.rammed_earth_thickness_m + 0.6 * p.adobe_vault_thickness_m)) / Math.max(1.0, archSpan * 0.18 + r.wind_gust_m_s * 0.015);
    const structuralFos = Math.min(bearingFos, archFos);
    const structuralPassed = structuralFos >= t.min_structural_fos;

    const insFactor = genome.materials.insulation === "aerogel_composite" ? 2.1 : genome.materials.insulation === "mli_regolith_blanket" ? 2.4 : 1.35;
    const rVal = p.insulation_thickness_m * insFactor * 18.0 + totalWall * 1.4;
    const ambientMid = 0.5 * (r.ambient_temp_min_c + r.ambient_temp_max_c);
    const activeShift = p.active_thermal_loop ? 0.85 : 0.35;
    const coreTemp = 20.0 * activeShift + (ambientMid + (r.solar_flux_w_m2 - 450) * 0.012) * (1.0 - activeShift) / Math.max(1.0, rVal * 0.15);
    const thermalPassed = coreTemp >= t.min_internal_temp_c && coreTemp <= t.max_internal_temp_c;
    const thermalMargin = Math.min(coreTemp - t.min_internal_temp_c, t.max_internal_temp_c - coreTemp);

    const radAtten = Math.exp(-arealDensityGcm2 / 145.0) + (p.portal_area_m2 / (archSpan * p.vault_length_m * 14.0));
    const doseMsv = r.radiation_unshielded_msv_yr * Math.min(1.0, radAtten);
    const radiationPassed = doseMsv <= t.max_radiation_dose_msv_yr;

    const sealMult = genome.materials.seal_system === "ptfe_mos2_labyrinth" ? 1.35 : genome.materials.seal_system === "fvmq_ptfe_eptfe" ? 1.1 : 0.65;
    const dustPenalty = 0.6 + r.dust_abrasion_index * 1.1 + r.electrostatic_regolith_kv * 0.12;
    const sealIndex = (p.seal_stages * sealMult) / Math.max(0.5, dustPenalty);
    const dustPassed = sealIndex >= t.min_dust_seal_margin;

    const habitableVolume = 0.5 * Math.PI * p.inner_radius_m * p.inner_radius_m * p.vault_length_m;
    const cropYieldKgYr = p.aeroponic_towers * p.aeroponic_tiers * 48.0 * (p.active_thermal_loop ? 1.12 : 0.88);
    const fabTimeHr = archVolume * 0.72 + p.aeroponic_towers * 1.15 + p.seal_stages * 8.0;
    const mtbfHr = (14000.0 + p.geopolymer_binder_pct * 320.0 + p.seal_stages * 1800.0) / (1.0 + r.dust_abrasion_index * 0.45 + r.freeze_thaw_cycles_yr * 0.0015);

    const reasons = [];
    if (!structuralPassed) reasons.push(`structural_stress: FoS=${round4(structuralFos)} < ${t.min_structural_fos}`);
    if (!thermalPassed) reasons.push(`thermal_envelope: core=${round2(coreTemp)} C outside [${t.min_internal_temp_c}, ${t.max_internal_temp_c}]`);
    if (!radiationPassed) reasons.push(`radiation_shielding: dose=${round2(doseMsv)} > ${t.max_radiation_dose_msv_yr} mSv/yr`);
    if (!dustPassed) reasons.push(`dust_grime_abrasion: seal_index=${round4(sealIndex)} < ${t.min_dust_seal_margin}`);

    return {
      schema_version: "1.0.0",
      genome_id: genome.genome_id,
      invention_id: genome.invention_id,
      profile_id: env.profile_id,
      body_preset: env.body_preset,
      evaluator_backend: "analytical-browser-phase1",
      qualified: reasons.length === 0,
      disqualification_reasons: reasons,
      gates: {
        structural_stress: {
          passed: structuralPassed,
          metric: round4(structuralFos),
          limit: t.min_structural_fos,
          unit: "FoS",
          margin: round4(structuralFos - t.min_structural_fos),
          detail: `Analytical browser FoS=${round2(structuralFos)} (bearing=${round2(bearingKpa)} kPa)`,
        },
        thermal_envelope: {
          passed: thermalPassed,
          metric: round2(coreTemp),
          limit: [t.min_internal_temp_c, t.max_internal_temp_c],
          unit: "C",
          margin: round2(thermalMargin),
          detail: `Core temp=${round2(coreTemp)} C, R-eff=${round2(rVal)}`,
        },
        radiation_shielding: {
          passed: radiationPassed,
          metric: round4(doseMsv),
          limit: t.max_radiation_dose_msv_yr,
          unit: "mSv/yr",
          margin: round4(t.max_radiation_dose_msv_yr - doseMsv),
          detail: `Areal density=${round2(arealDensityGcm2)} g/cm2, dose=${round2(doseMsv)} mSv/yr`,
        },
        dust_grime_abrasion: {
          passed: dustPassed,
          metric: round4(sealIndex),
          limit: t.min_dust_seal_margin,
          unit: "seal_index",
          margin: round4(sealIndex - t.min_dust_seal_margin),
          detail: `${p.seal_stages}-stage ${genome.materials.seal_system} seal_index=${round2(sealIndex)}`,
        },
      },
      objectives: {
        mass_embodied_energy: {
          mass_kg: round2(massKg),
          embodied_energy_mj: round2(embodiedEnergyMj),
          score: round2(embodiedEnergyMj),
          direction: "minimize",
        },
        fabrication_time_hr: {
          value: round2(fabTimeHr),
          unit: "hr",
          direction: "minimize",
        },
        durability_mtbf_hr: {
          value: round2(mtbfHr),
          unit: "hr",
          direction: "maximize",
        },
        functional_output: {
          habitable_volume_m3: round2(habitableVolume),
          crop_yield_kg_yr: round2(cropYieldKgYr),
          score: round2(cropYieldKgYr),
          unit: "kg_yr",
          direction: "maximize",
          crop_mode: "aeroponic_polyculture_plant_only",
          biota_policy: "plant_only_closed_loop",
        },
      },
      descriptors: {
        shell_areal_density_g_cm2: round4(arealDensityGcm2),
        specific_yield_kg_per_m3: round4(cropYieldKgYr / Math.max(1.0, habitableVolume)),
      },
      pareto: {
        rank: 1,
        crowding_distance: 1.0,
      },
    };
  }

  function mutateGenome(parent, gen, idx, env) {
    const p = { ...parent.parameters };
    for (const [k, [lo, hi]] of Object.entries(PARAM_BOUNDS)) {
      const span = hi - lo;
      const delta = (Math.random() - 0.5) * 0.16 * span;
      let next = clamp((p[k] ?? lo) + delta, lo, hi);
      if (k === "aeroponic_towers" || k === "aeroponic_tiers" || k === "seal_stages") {
        next = Math.round(next);
      } else {
        next = round6(next);
      }
      p[k] = next;
    }
    p.active_thermal_loop = Math.random() < 0.1 ? !p.active_thermal_loop : Boolean(p.active_thermal_loop);

    const mats = { ...parent.materials };
    if (Math.random() < 0.2) {
      const keys = Object.keys(MATERIALS);
      const mk = keys[Math.floor(Math.random() * keys.length)];
      const opts = MATERIALS[mk];
      mats[mk] = opts[Math.floor(Math.random() * opts.length)];
    }

    return {
      schema_version: "1.0.0",
      genome_id: `manna-vault-119-${env.body_preset}-live-g${String(gen).padStart(2, "0")}-i${String(idx).padStart(3, "0")}`,
      invention_id: "manna-vault-119",
      plugin_version: "1.0.0",
      parameters: p,
      materials: mats,
      metadata: {
        generation: gen,
        seed: 42 + gen,
        parent_ids: [parent.genome_id],
        origin: "browser_nsga2",
      },
    };
  }

  function runLiveEvolutionStep() {
    const env = getActiveEnvironment();
    if (!env) return;
    const key = `${state.activeInvention}:${getArchiveKey()}`;
    const current = [...getActiveCandidates()];
    if (current.length === 0) return;

    state.generation += 1;
    const parents = current.filter((c) => c.fitness && c.fitness.qualified);
    const pool = parents.length > 0 ? parents : current;

    const offspring = [];
    for (let i = 0; i < 8; i += 1) {
      const parent = pool[i % pool.length].genome;
      const childGenome = mutateGenome(parent, state.generation, i, env);
      const childFitness = evaluateAnalytical(childGenome, env);
      offspring.push({ genome: childGenome, fitness: childFitness });
    }

    const combined = [...offspring, ...current].slice(0, 80);
    state.liveCandidatesByKey[key] = combined;
    state.selectedCandidateId = offspring[0].genome.genome_id;
    renderAll();
  }

  function exportSelectedGenome() {
    const candidates = getActiveCandidates();
    const chosen =
      candidates.find((c) => c.genome.genome_id === state.selectedCandidateId) || candidates[0];
    if (!chosen) return;

    const payload = JSON.stringify(chosen.genome, null, 2);
    const blob = new Blob([payload], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${chosen.genome.genome_id}-genome.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function renderTelemetry() {
    const env = getActiveEnvironment();
    if (!env) return;
    document.getElementById("env-name").textContent = env.name;
    document.getElementById("env-desc").textContent = env.description;

    const r = env.regime;
    const items = [
      ["Gravity", `${r.gravity_m_s2} m/s²`],
      ["Temp Range", `${r.ambient_temp_min_c}°C to ${r.ambient_temp_max_c}°C`],
      ["Solar Flux", `${r.solar_flux_w_m2} W/m²`],
      ["Radiation", `${r.radiation_unshielded_msv_yr} mSv/yr`],
      ["Snow Load", `${r.snow_overburden_kpa} kPa`],
      ["Dust Abrasion", `${r.dust_abrasion_index}`],
      ["Electrostatic", `${r.electrostatic_regolith_kv} kV`],
      ["Bearing Limit", `${r.soil_bearing_limit_kpa} kPa`],
    ];

    const grid = document.getElementById("env-telemetry");
    grid.innerHTML = items
      .map(
        ([label, val]) =>
          `<div class="telemetry-card"><div class="t-label">${label}</div><div class="t-val">${val}</div></div>`
      )
      .join("");
  }

  function renderParetoCanvas(candidates) {
    const canvas = document.getElementById("pareto-canvas");
    const ctx = canvas.getContext("2d");
    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    const pad = { top: 24, right: 24, bottom: 38, left: 64 };
    const plotW = w - pad.left - pad.right;
    const plotH = h - pad.top - pad.bottom;

    ctx.strokeStyle = "#253452";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(pad.left, pad.top);
    ctx.lineTo(pad.left, h - pad.bottom);
    ctx.lineTo(w - pad.right, h - pad.bottom);
    ctx.stroke();

    ctx.fillStyle = "#93a7c7";
    ctx.font = "11px sans-serif";
    ctx.fillText("Embodied Energy (MJ) → (minimize)", pad.left + plotW / 2 - 80, h - 10);
    ctx.save();
    ctx.translate(16, pad.top + plotH / 2 + 45);
    ctx.rotate(-Math.PI / 2);
    ctx.fillText("Crop Yield (kg/yr) ↑", 0, 0);
    ctx.restore();

    if (candidates.length === 0) return;

    const xs = candidates.map((c) => c.fitness.objectives.mass_embodied_energy.embodied_energy_mj);
    const ys = candidates.map((c) => getFunctionalScore(c.fitness));
    const minX = Math.min(...xs);
    const maxX = Math.max(...xs) || minX + 1;
    const minY = Math.min(...ys);
    const maxY = Math.max(...ys) || minY + 1;

    state.canvasPoints = [];
    for (const c of candidates) {
      const xVal = c.fitness.objectives.mass_embodied_energy.embodied_energy_mj;
      const yVal = getFunctionalScore(c.fitness);
      const px = pad.left + ((xVal - minX) / Math.max(1e-6, maxX - minX)) * plotW;
      const py = h - pad.bottom - ((yVal - minY) / Math.max(1e-6, maxY - minY)) * plotH;

      const isSelected = c.genome.genome_id === state.selectedCandidateId;
      const isQualified = Boolean(c.fitness.qualified);
      const isPareto = isQualified && c.fitness.pareto && c.fitness.pareto.rank === 1;

      ctx.beginPath();
      ctx.arc(px, py, isSelected ? 7 : 4.5, 0, Math.PI * 2);
      ctx.fillStyle = isSelected ? "#f59e0b" : isPareto ? "#a855f7" : isQualified ? "#22c55e" : "#ef4444";
      ctx.fill();
      if (isSelected) {
        ctx.strokeStyle = "#ffffff";
        ctx.lineWidth = 2;
        ctx.stroke();
      }
      state.canvasPoints.push({ px, py, id: c.genome.genome_id });
    }
  }

  function renderInspector(candidates) {
    const selected =
      candidates.find((c) => c.genome.genome_id === state.selectedCandidateId) || candidates[0];
    if (!selected) return;
    state.selectedCandidateId = selected.genome.genome_id;

    const badge = document.getElementById("selected-status-badge");
    badge.textContent = selected.fitness.qualified ? "QUALIFIED" : "DISQUALIFIED";
    badge.className = `status-badge ${selected.fitness.qualified ? "qualified" : "disqualified"}`;

    document.getElementById("selected-meta").textContent =
      `${selected.genome.genome_id} · backend=${selected.fitness.evaluator_backend} · gen=${selected.genome.metadata.generation}`;

    const gateLabels = {
      structural_stress: "Structural Stress",
      thermal_envelope: "Thermal Envelope",
      radiation_shielding: "Radiation Shielding",
      dust_grime_abrasion: "Dust / Grime / Abrasion",
    };

    const gatesGrid = document.getElementById("gates-grid");
    gatesGrid.innerHTML = Object.entries(gateLabels)
      .map(([k, label]) => {
        const g = selected.fitness.gates[k];
        return `<div class="gate-card ${g.passed ? "pass" : "fail"}">
          <div class="gate-title"><span>${label}</span><span>${g.passed ? "PASS" : "FAIL"}</span></div>
          <div class="gate-val">${g.metric} ${g.unit}</div>
          <div class="gate-detail">${g.detail}</div>
        </div>`;
      })
      .join("");

    const obj = selected.fitness.objectives;
    const objItems = [
      ["Embodied Energy", `${obj.mass_embodied_energy.embodied_energy_mj.toLocaleString()} MJ`],
      ["Fabrication Time", `${obj.fabrication_time_hr.value} hr`],
      ["Durability (MTBF)", `${obj.durability_mtbf_hr.value.toLocaleString()} hr`],
      ["Functional Output", `${getFunctionalScore(selected.fitness).toLocaleString()} ${obj.functional_output.unit || ""}`],
    ];
    document.getElementById("objectives-grid").innerHTML = objItems
      .map(
        ([label, val]) =>
          `<div class="obj-card"><div class="t-label">${label}</div><div class="obj-val">${val}</div></div>`
      )
      .join("");

    document.getElementById("genome-preview").textContent = JSON.stringify(selected.genome, null, 2);
  }

  function renderTable(candidates) {
    const tbody = document.getElementById("candidates-tbody");
    const visible = state.qualifiedOnly
      ? candidates.filter((c) => c.fitness && c.fitness.qualified)
      : candidates;

    tbody.innerHTML = visible
      .slice(0, 40)
      .map((c) => {
        const g = c.fitness.gates;
        const o = c.fitness.objectives;
        const isSel = c.genome.genome_id === state.selectedCandidateId;
        return `<tr class="candidate-row ${isSel ? "selected" : ""}" data-candidate-id="${c.genome.genome_id}">
          <td>${c.genome.genome_id}</td>
          <td class="${c.fitness.qualified ? "cell-pass" : "cell-fail"}">${c.fitness.qualified ? "QUALIFIED" : "DISQUALIFIED"}</td>
          <td class="${g.structural_stress.passed ? "cell-pass" : "cell-fail"}">${g.structural_stress.metric}</td>
          <td class="${g.thermal_envelope.passed ? "cell-pass" : "cell-fail"}">${g.thermal_envelope.metric}</td>
          <td class="${g.radiation_shielding.passed ? "cell-pass" : "cell-fail"}">${g.radiation_shielding.metric}</td>
          <td class="${g.dust_grime_abrasion.passed ? "cell-pass" : "cell-fail"}">${g.dust_grime_abrasion.metric}</td>
          <td>${o.mass_embodied_energy.embodied_energy_mj.toLocaleString()}</td>
          <td>${o.fabrication_time_hr.value}</td>
          <td>${o.durability_mtbf_hr.value.toLocaleString()}</td>
          <td>${getFunctionalScore(c.fitness).toLocaleString()}</td>
        </tr>`;
      })
      .join("");
  }

  function renderAll() {
    const candidates = getActiveCandidates();
    const qualifiedCount = candidates.filter((c) => c.fitness && c.fitness.qualified).length;
    const paretoCount = candidates.filter(
      (c) => c.fitness && c.fitness.qualified && c.fitness.pareto && c.fitness.pareto.rank === 1
    ).length;

    document.getElementById("stat-generation").textContent = String(state.generation);
    document.getElementById("stat-candidates").textContent = String(candidates.length);
    document.getElementById("stat-qualified").textContent = String(qualifiedCount);
    document.getElementById("stat-pareto").textContent = String(paretoCount);

    renderTelemetry();
    renderInspector(candidates);
    renderTable(candidates);
    renderParetoCanvas(candidates);
  }

  function bindEvents() {
    document.querySelectorAll(".btn-invention").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.activeInvention = btn.dataset.invention;
        document.querySelectorAll(".btn-invention").forEach((b) => {
          const active = b === btn;
          b.classList.toggle("active", active);
          b.setAttribute("aria-pressed", String(active));
        });
        state.selectedCandidateId = null;
        renderAll();
      });
    });

    document.querySelectorAll(".btn-profile").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.activeProfile = btn.dataset.profile;
        document.querySelectorAll(".btn-profile").forEach((b) => {
          const active = b === btn;
          b.classList.toggle("active", active);
          b.setAttribute("aria-pressed", String(active));
        });
        document.getElementById("preset-group").hidden = state.activeProfile !== "lunar_martian";
        state.selectedCandidateId = null;
        renderAll();
      });
    });

    document.querySelectorAll(".btn-preset").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.activePreset = btn.dataset.preset;
        document.querySelectorAll(".btn-preset").forEach((b) => {
          const active = b === btn;
          b.classList.toggle("active", active);
          b.setAttribute("aria-pressed", String(active));
        });
        state.selectedCandidateId = null;
        renderAll();
      });
    });

    document.getElementById("btn-evolve").addEventListener("click", runLiveEvolutionStep);
    document.getElementById("btn-export-genome").addEventListener("click", exportSelectedGenome);

    document.getElementById("filter-qualified").addEventListener("change", (ev) => {
      state.qualifiedOnly = Boolean(ev.target.checked);
      renderTable(getActiveCandidates());
    });

    document.getElementById("candidates-tbody").addEventListener("click", (ev) => {
      const row = ev.target.closest("tr[data-candidate-id]");
      if (!row) return;
      state.selectedCandidateId = row.dataset.candidateId;
      renderAll();
    });

    document.getElementById("pareto-canvas").addEventListener("click", (ev) => {
      const canvas = ev.currentTarget;
      const rect = canvas.getBoundingClientRect();
      const x = ((ev.clientX - rect.left) / rect.width) * canvas.width;
      const y = ((ev.clientY - rect.top) / rect.height) * canvas.height;
      let best = null;
      let bestDist = 18;
      for (const pt of state.canvasPoints) {
        const d = Math.hypot(pt.px - x, pt.py - y);
        if (d < bestDist) {
          bestDist = d;
          best = pt;
        }
      }
      if (best) {
        state.selectedCandidateId = best.id;
        renderAll();
      }
    });
  }

  async function init() {
    bindEvents();
    const [envRes, mannaRes, striderRes] = await Promise.all([
      fetch("./data/environments.json"),
      fetch("./data/manna_vault_archive.json"),
      fetch("./data/strider_m_archive.json"),
    ]);
    state.environments = await envRes.json();
    state.archives["manna-vault-119"] = await mannaRes.json();
    state.archives["strider-m-100"] = await striderRes.json();
    renderAll();
  }

  init().catch((err) => {
    console.error("Failed to initialize General Invention Lab:", err);
  });
})();

