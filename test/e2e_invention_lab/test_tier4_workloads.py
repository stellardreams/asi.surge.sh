"""Tier 4 E2E tests: Real-world application campaign workloads (T4-W1 .. T4-W5)."""

from __future__ import annotations

import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from test.e2e_invention_lab.cdp_driver import HeadlessCDPSession, LocalStaticServer
from test.e2e_invention_lab.fixtures import (
    reference_manna_vault_genome,
    shielded_lunar_genome,
    single_stage_dust_fail_genome,
    unshielded_radiation_fail_genome,
)
from test.e2e_invention_lab.harness import (
    REPO_ROOT,
    InventionLabCLI,
    assert_all_finite,
    assert_deb_constraint_domination,
    assert_fitness_parity,
    assert_pareto_nondominated,
    assert_valid_fitness_contract,
    assert_zero_insect_farming,
    load_strict_json,
    loads_strict_json,
    validate_with_schema,
)

REQUIRED_FIELDCRAFT_COMMANDS: tuple[str, ...] = (
    "model.units",
    "mesh.block",
    "model.material.create",
    "model.boundary_condition.create",
    "model.load.create",
    "model.step.create",
    "solve.static",
    "solve.probe",
)


def _write_json(path: Path, payload: Any) -> Path:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def _extract_profile_archive(
    archive: dict[str, Any],
    profile_id: str,
    preset: str | None = None,
) -> dict[str, Any]:
    """Validate archive.json and extract the ProfileArchive matching profile_id/preset."""
    validate_with_schema(archive, "archive.schema.json")
    profiles = archive.get("profiles")
    if not isinstance(profiles, dict) or not profiles:
        raise AssertionError("Archive missing non-empty 'profiles' mapping")

    if preset is not None:
        for entry in profiles.values():
            env = entry.get("environment", {})
            if env.get("profile_id") == profile_id and env.get("body_preset") == preset:
                return entry
        if preset in profiles:
            return profiles[preset]

    for key, entry in profiles.items():
        env = entry.get("environment", {})
        if env.get("profile_id") == profile_id or key == profile_id:
            return entry

    raise AssertionError(
        f"Profile {profile_id!r} (preset={preset!r}) not found in archive keys={list(profiles.keys())}"
    )


def _assert_fieldcraft_job_valid(commands: Any) -> list[dict[str, Any]]:
    if not isinstance(commands, list) or len(commands) < len(REQUIRED_FIELDCRAFT_COMMANDS):
        raise AssertionError(f"Expected non-empty FieldCraft command list, got {type(commands).__name__}")
    assert_all_finite(commands)
    cmd_names: set[str] = set()
    for idx, item in enumerate(commands):
        if not isinstance(item, dict):
            raise AssertionError(f"FieldCraft item[{idx}] must be dict, got {type(item).__name__}")
        cmd = item.get("command")
        params = item.get("params")
        if not isinstance(cmd, str) or not cmd.strip():
            raise AssertionError(f"FieldCraft item[{idx}] invalid command: {item!r}")
        if not isinstance(params, dict):
            raise AssertionError(f"FieldCraft item[{idx}] invalid params: {item!r}")
        cmd_names.add(cmd)
    missing = [req for req in REQUIRED_FIELDCRAFT_COMMANDS if req not in cmd_names]
    if missing:
        raise AssertionError(f"FieldCraft job missing required command(s): {missing}")
    return commands


def _extract_gravity_magnitude(commands: list[dict[str, Any]]) -> float:
    for item in commands:
        if item["command"] == "model.load.create":
            params = item["params"]
            if params.get("type") == "gravity" and isinstance(params.get("acceleration"), list):
                vec = [float(x) for x in params["acceleration"]]
                return math.sqrt(sum(v * v for v in vec))
    raise AssertionError("No gravity load found in FieldCraft job")


def _extract_units_system(commands: list[dict[str, Any]]) -> str:
    for item in commands:
        if item["command"] == "model.units":
            return str(item["params"].get("system", ""))
    return ""


def _extract_temperature_bcs(commands: list[dict[str, Any]]) -> list[float]:
    return [
        float(item["params"]["value"])
        for item in commands
        if item["command"] == "model.boundary_condition.create"
        and item["params"].get("type") == "temperature"
        and isinstance(item["params"].get("value"), (int, float))
    ]


def _extract_pressure_loads(commands: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        item["params"]
        for item in commands
        if item["command"] == "model.load.create"
        and item["params"].get("type") == "pressure"
    ]


def _cdp_select_profile(
    cdp: HeadlessCDPSession,
    profile_id: str,
    preset: str | None = None,
) -> None:
    profile_tokens = {
        "arctic_permafrost": ["arctic_permafrost", "arctic", "permafrost"],
        "equatorial_arid": ["equatorial_arid", "equatorial", "arid"],
        "lunar_martian": ["lunar_martian", "lunar / martian", "lunar", "martian"],
    }[profile_id]
    unambiguous_profile_tokens = {
        "arctic_permafrost": ["arctic_permafrost", "arctic", "permafrost"],
        "equatorial_arid": ["equatorial_arid", "equatorial", "arid"],
        "lunar_martian": ["lunar_martian", "lunar / martian"],
    }[profile_id]
    preset_tokens = {
        "lunar_0.16g": ["lunar_0.16g", "0.16g", "0.16", "moon", "1.625"],
        "martian_0.38g": ["martian_0.38g", "0.38g", "0.38", "mars", "3.721"],
    }.get(preset or "", [])

    script = f"""
    (() => {{
      const profileId = {json.dumps(profile_id)};
      const preset = {json.dumps(preset)};
      const profileTokens = {json.dumps(profile_tokens)};
      const unambiguousProfileTokens = {json.dumps(unambiguous_profile_tokens)};
      const presetTokens = {json.dumps(preset_tokens)};
      const isVisible = (el) => {{
        const style = window.getComputedStyle(el);
        if (style.display === 'none' || style.visibility === 'hidden') return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
      }};
      const matchTokens = (text, tokens) => {{
        const lower = (text || '').toLowerCase();
        return tokens.some((tok) => lower.includes(tok.toLowerCase()));
      }};
      const isExcludedForPreset = (val, text, el) => {{
        const v = (val || '').trim().toLowerCase();
        const pLower = (preset || '').toLowerCase();
        const dpre = (el && el.dataset ? (el.dataset.preset || el.dataset.bodyPreset || '') : '').trim().toLowerCase();
        if (pLower && (v === pLower || dpre === pLower)) return false;
        if (v === 'lunar_martian') return true;
        if (/lunar\\s*\\/\\s*martian/i.test(text || '') && !dpre) return true;
        if (el && el.dataset) {{
          const dp = (el.dataset.profile || el.dataset.profileId || '').trim().toLowerCase();
          if (dp === 'lunar_martian' && !dpre) return true;
        }}
        return false;
      }};
      const triggerSelect = (tokens, exactId, excludeLunarMartian, skipCombinedPresetControls) => {{
        const exactLower = exactId ? exactId.toLowerCase() : '';
        const selects = Array.from(document.querySelectorAll('select')).filter(isVisible);
        const clickables = Array.from(document.querySelectorAll(
          'button, [role="tab"], [role="radio"], input[type="radio"], [data-profile], [data-preset], [data-body-preset]'
        )).filter(isVisible);

        if (exactLower) {{
          for (const sel of selects) {{
            for (const opt of sel.options) {{
              if (excludeLunarMartian && isExcludedForPreset(opt.value, opt.textContent, opt)) continue;
              const val = (opt.value || '').toLowerCase();
              const dpre = ((opt.dataset && (opt.dataset.preset || opt.dataset.bodyPreset)) || '').toLowerCase();
              const dprof = ((opt.dataset && (opt.dataset.profile || opt.dataset.profileId)) || '').toLowerCase();
              if (skipCombinedPresetControls && dpre) continue;
              const matched = excludeLunarMartian
                ? (val === exactLower || dpre === exactLower)
                : (val === exactLower || dprof === exactLower);
              if (matched) {{
                if (sel.value !== opt.value) {{
                  sel.value = opt.value;
                  sel.dispatchEvent(new Event('input', {{ bubbles: true }}));
                  sel.dispatchEvent(new Event('change', {{ bubbles: true }}));
                }}
                return {{ kind: 'select', value: opt.value }};
              }}
            }}
          }}
          for (const el of clickables) {{
            if (excludeLunarMartian && isExcludedForPreset(el.value, el.textContent, el)) continue;
            const dprof = (el.dataset.profile || el.dataset.profileId || '').toLowerCase();
            const dpre = (el.dataset.preset || el.dataset.bodyPreset || '').toLowerCase();
            if (skipCombinedPresetControls && dpre) continue;
            const val = (el.value || '').toLowerCase();
            const matched = excludeLunarMartian
              ? (dpre === exactLower || val === exactLower)
              : (dprof === exactLower || val === exactLower);
            if (matched) {{
              el.click();
              return {{ kind: 'click', text: (el.textContent || el.value || '').trim() }};
            }}
          }}
        }}

        for (const sel of selects) {{
          for (const opt of sel.options) {{
            if (excludeLunarMartian && isExcludedForPreset(opt.value, opt.textContent, opt)) continue;
            if (skipCombinedPresetControls && opt.dataset && (opt.dataset.preset || opt.dataset.bodyPreset)) continue;
            const val = (opt.value || '').toLowerCase();
            const txt = (opt.textContent || '').toLowerCase();
            if (matchTokens(val + ' ' + txt, tokens)) {{
              if (sel.value !== opt.value) {{
                sel.value = opt.value;
                sel.dispatchEvent(new Event('input', {{ bubbles: true }}));
                sel.dispatchEvent(new Event('change', {{ bubbles: true }}));
              }}
              return {{ kind: 'select', value: opt.value }};
            }}
          }}
        }}
        for (const el of clickables) {{
          if (excludeLunarMartian && isExcludedForPreset(el.value, el.textContent, el)) continue;
          if (skipCombinedPresetControls && (el.dataset.preset || el.dataset.bodyPreset)) continue;
          const attrBlob = [
            el.dataset.profile || '',
            el.dataset.profileId || '',
            el.dataset.preset || '',
            el.dataset.bodyPreset || '',
            el.getAttribute('aria-label') || '',
            el.value || '',
            el.textContent || '',
          ].join(' ');
          if (matchTokens(attrBlob, tokens)) {{
            el.click();
            return {{ kind: 'click', text: (el.textContent || el.value || '').trim() }};
          }}
        }}
        return null;
      }};

      if (preset && presetTokens.length) {{
        const profFirst = triggerSelect(unambiguousProfileTokens, profileId, false, true);
        if (profFirst) return {{ ok: true, step: 'profile', detail: profFirst }};
        const directPreset = triggerSelect(presetTokens, preset, true, false);
        if (directPreset) return {{ ok: true, step: 'direct-preset', detail: directPreset }};
      }}
      const profRes = triggerSelect(profileTokens, profileId, false, Boolean(preset));
      if (!profRes) return {{ ok: false, reason: 'No profile control matched ' + profileId }};
      return {{ ok: true, step: 'profile', detail: profRes }};
    }})()
    """
    res = cdp.eval_js(script)
    if not isinstance(res, dict) or not res.get("ok"):
        raise AssertionError(f"Failed to select profile={profile_id!r}, preset={preset!r}: {res!r}")
    cdp.drain_events(0.25)

    if preset and res.get("step") == "profile":
        cdp.eval_js(
            f"""
            (() => {{
              const preset = {json.dumps(preset)};
              const presetTokens = {json.dumps(preset_tokens)};
              const presetLower = preset.toLowerCase();
              const isVisible = (el) => {{
                const style = window.getComputedStyle(el);
                if (style.display === 'none' || style.visibility === 'hidden') return false;
                const r = el.getBoundingClientRect();
                return r.width > 0 && r.height > 0;
              }};
              const matchTokens = (text, tokens) => {{
                const lower = (text || '').toLowerCase();
                return tokens.some((tok) => lower.includes(tok.toLowerCase()));
              }};
              const isExcludedForPreset = (val, text, el) => {{
                const v = (val || '').trim().toLowerCase();
                const dpre = (el && el.dataset ? (el.dataset.preset || el.dataset.bodyPreset || '') : '').trim().toLowerCase();
                if (v === presetLower || dpre === presetLower) return false;
                if (v === 'lunar_martian') return true;
                if (/lunar\\s*\\/\\s*martian/i.test(text || '') && !dpre) return true;
                if (el && el.dataset) {{
                  const dp = (el.dataset.profile || el.dataset.profileId || '').trim().toLowerCase();
                  if (dp === 'lunar_martian' && !dpre) return true;
                }}
                return false;
              }};
              const selects = Array.from(document.querySelectorAll('select')).filter(isVisible);
              const clickables = Array.from(document.querySelectorAll(
                'button, [role="tab"], [role="radio"], input[type="radio"], [data-preset], [data-body-preset]'
              )).filter(isVisible);

              for (const sel of selects) {{
                for (const opt of sel.options) {{
                  if (isExcludedForPreset(opt.value, opt.textContent, opt)) continue;
                  const val = (opt.value || '').toLowerCase();
                  const dpre = ((opt.dataset && (opt.dataset.preset || opt.dataset.bodyPreset)) || '').toLowerCase();
                  if (val === presetLower || dpre === presetLower) {{
                    if (sel.value !== opt.value) {{
                      sel.value = opt.value;
                      sel.dispatchEvent(new Event('input', {{ bubbles: true }}));
                      sel.dispatchEvent(new Event('change', {{ bubbles: true }}));
                    }}
                    return true;
                  }}
                }}
              }}
              for (const el of clickables) {{
                if (isExcludedForPreset(el.value, el.textContent, el)) continue;
                const dpre = (el.dataset.preset || el.dataset.bodyPreset || '').toLowerCase();
                const val = (el.value || '').toLowerCase();
                if (dpre === presetLower || val === presetLower) {{
                  el.click();
                  return true;
                }}
              }}
              for (const sel of selects) {{
                for (const opt of sel.options) {{
                  if (isExcludedForPreset(opt.value, opt.textContent, opt)) continue;
                  const val = (opt.value || '').toLowerCase();
                  const txt = (opt.textContent || '').toLowerCase();
                  if (matchTokens(val + ' ' + txt, presetTokens)) {{
                    if (sel.value !== opt.value) {{
                      sel.value = opt.value;
                      sel.dispatchEvent(new Event('input', {{ bubbles: true }}));
                      sel.dispatchEvent(new Event('change', {{ bubbles: true }}));
                    }}
                    return true;
                  }}
                }}
              }}
              for (const el of clickables) {{
                if (isExcludedForPreset(el.value, el.textContent, el)) continue;
                const blob = [
                  el.dataset.preset || '',
                  el.dataset.bodyPreset || '',
                  el.getAttribute('aria-label') || '',
                  el.value || '',
                  el.textContent || '',
                ].join(' ');
                if (matchTokens(blob, presetTokens)) {{
                  el.click();
                  return true;
                }}
              }}
              return false;
            }})()
            """
        )
        cdp.drain_events(0.25)

    expected_hints = {
        ("arctic_permafrost", None): ["arctic", "-40", "9.8"],
        ("equatorial_arid", None): ["arid", "equatorial", "45"],
        ("lunar_martian", "lunar_0.16g"): ["0.16", "1.625", "420"],
        ("lunar_martian", "martian_0.38g"): ["mars", "0.38", "3.721", "240"],
    }.get((profile_id, preset), [profile_id])
    cdp.wait_for(
        f"{json.dumps(expected_hints)}.some(h => document.body.innerText.toLowerCase().includes(h.toLowerCase()))",
        timeout=10.0,
    )


def _cdp_run_live_evolution(cdp: HeadlessCDPSession) -> None:
    clicked = cdp.eval_js(
        """
        (() => {
          const isVisible = (el) => {
            const style = window.getComputedStyle(el);
            if (style.display === 'none' || style.visibility === 'hidden') return false;
            const r = el.getBoundingClientRect();
            return r.width > 0 && r.height > 0;
          };
          const buttons = Array.from(document.querySelectorAll('button, [role="button"], input[type="button"], input[type="submit"]'))
            .filter(el => !el.disabled && isVisible(el));
          const patterns = [/evolve/i, /evolution/i, /optimize/i, /^run\\b/i];
          for (const pat of patterns) {
            const match = buttons.find(el => {
              const label = [el.textContent || '', el.getAttribute('aria-label') || '', el.id || '', el.value || ''].join(' ');
              return pat.test(label);
            });
            if (match) {
              match.click();
              return (match.textContent || match.id || 'clicked').trim();
            }
          }
          return null;
        })()
        """
    )
    if not clicked:
        raise AssertionError("Could not find an enabled live evolution trigger button in /lab/")

    cdp.wait_for(
        """
        (() => {
          const txt = document.body.innerText || '';
          const running = /\\bevolving\\b|\\brunning\\b/i.test(txt) && !/\\bcomplete|\\bdone|\\bfinished/i.test(txt);
          return !running && (/qualified|rank\\s*1|pareto|generation|gen\\s*\\d+/i.test(txt));
        })()
        """,
        timeout=20.0,
    )
    cdp.drain_events(0.3)


def _cdp_select_qualified_candidate(cdp: HeadlessCDPSession) -> None:
    cdp.eval_js(
        """
        (() => {
          const isVisible = (el) => {
            const style = window.getComputedStyle(el);
            if (style.display === 'none' || style.visibility === 'hidden') return false;
            const r = el.getBoundingClientRect();
            return r.width > 0 && r.height > 0;
          };
          const rows = Array.from(document.querySelectorAll('[data-genome-id], tbody tr, [role="row"], .candidate-card, .candidate-row, .candidate-item'))
            .filter(isVisible);
          const qualifiedRow = rows.find(r => {
            const t = (r.textContent || '').toLowerCase();
            return (t.includes('qualified') || t.includes('pass')) && !t.includes('disqualified');
          });
          if (qualifiedRow) {
            qualifiedRow.click();
            return true;
          }
          if (rows.length > 0) {
            rows[0].click();
            return true;
          }
          return false;
        })()
        """
    )
    cdp.drain_events(0.2)


def _cdp_export_genome_json(cdp: HeadlessCDPSession, fallback_dir: Path) -> tuple[Path, dict[str, Any]]:
    clicked = cdp.eval_js(
        """
        (() => {
          const isVisible = (el) => {
            const style = window.getComputedStyle(el);
            if (style.display === 'none' || style.visibility === 'hidden') return false;
            const r = el.getBoundingClientRect();
            return r.width > 0 && r.height > 0;
          };
          const controls = Array.from(document.querySelectorAll('button, a[download], [role="button"]'))
            .filter(el => !el.disabled && isVisible(el));
          const patterns = [
            /export.*genome/i,
            /download.*genome/i,
            /genome\\.json/i,
            /export\\s*json/i,
            /^export$/i,
          ];
          for (const pat of patterns) {
            const match = controls.find(el => {
              const label = [
                el.textContent || '',
                el.getAttribute('aria-label') || '',
                el.getAttribute('download') || '',
                el.id || '',
              ].join(' ');
              return pat.test(label);
            });
            if (match) {
              match.click();
              return (match.textContent || match.id || 'export').trim();
            }
          }
          return null;
        })()
        """
    )
    if not clicked:
        raise AssertionError("Could not find genome.json export control in /lab/")

    downloaded_path: Path | None = None
    try:
        downloaded_path = cdp.wait_for_download("genome", timeout=8.0)
    except TimeoutError:
        try:
            downloaded_path = cdp.wait_for_download(".json", timeout=3.0)
        except TimeoutError:
            downloaded_path = None

    if downloaded_path is not None:
        return downloaded_path, load_strict_json(downloaded_path)

    preview_text = cdp.eval_js(
        """
        (() => {
          for (const el of document.querySelectorAll('pre, code, textarea')) {
            const txt = (el.value !== undefined ? el.value : el.textContent) || '';
            if (txt.includes('"schema_version"') && txt.includes('"parameters"') && txt.includes('"materials"')) {
              return txt;
            }
          }
          return null;
        })()
        """
    )
    if not preview_text:
        raise AssertionError("Triggered genome export in /lab/ but no .json download or inline JSON appeared")

    parsed = loads_strict_json(preview_text)
    out_file = fallback_dir / "exported_genome.json"
    _write_json(out_file, parsed)
    return out_file, parsed


def _cdp_evaluate_with_lab_engine(
    cdp: HeadlessCDPSession,
    genome: dict[str, Any],
    profile_id: str,
    preset: str | None = None,
) -> dict[str, Any]:
    script = f"""
    (async () => {{
      const genome = {json.dumps(genome)};
      const profileId = {json.dumps(profile_id)};
      const preset = {json.dumps(preset)};

      const resp = await fetch('/lab/data/environments.json');
      if (!resp.ok) throw new Error('Failed to fetch /lab/data/environments.json: ' + resp.status);
      const envsData = await resp.json();

      let env = null;
      const pool = Array.isArray(envsData)
        ? envsData
        : (envsData.profiles && typeof envsData.profiles === 'object' ? Object.values(envsData.profiles) : Object.values(envsData));
      if (!Array.isArray(envsData) && envsData[profileId]) {{
        env = envsData[profileId];
      }} else {{
        env = pool.find(e => e && e.profile_id === profileId) || null;
      }}
      if (!env) throw new Error('Environment not found: ' + profileId);

      let resolvedEnv = JSON.parse(JSON.stringify(env));
      if (preset && resolvedEnv.variants && resolvedEnv.variants[preset]) {{
        const v = resolvedEnv.variants[preset];
        resolvedEnv = {{
          ...resolvedEnv,
          name: v.name || resolvedEnv.name,
          body_preset: v.body_preset || preset,
          description: v.description || resolvedEnv.description,
          regime: v.regime || resolvedEnv.regime,
          survival_thresholds: v.survival_thresholds || resolvedEnv.survival_thresholds,
        }};
      }}

      const mod = await import('/lab/engine.js');
      const preferred = ['evaluateGenome', 'evaluateCandidate', 'evaluate', 'evaluateFitness', 'computeFitness'];
      const candidates = [];
      for (const name of preferred) {{
        if (typeof mod[name] === 'function') candidates.push(mod[name]);
      }}
      for (const [k, fn] of Object.entries(mod)) {{
        if (typeof fn === 'function' && !preferred.includes(k)) candidates.push(fn);
      }}

      for (const fn of candidates) {{
        for (const args of [[genome, resolvedEnv, preset], [genome, resolvedEnv]]) {{
          try {{
            const out = fn(...args);
            if (out && typeof out === 'object' && out.gates && out.objectives && typeof out.qualified === 'boolean') {{
              return out;
            }}
          }} catch (_err) {{
          }}
        }}
      }}
      throw new Error('No fitness evaluator export found in /lab/engine.js');
    }})()
    """
    result = cdp.eval_js(script, await_promise=True, timeout=15.0)
    if not isinstance(result, dict):
        raise AssertionError(f"Expected dict fitness output from /lab/engine.js, got {result!r}")
    return result


class TestTier4Workloads(unittest.TestCase):
    """Tier 4: Real-world end-to-end campaign workloads (5 tests: T4-W1 .. T4-W5)."""

    def setUp(self) -> None:
        self.cli = InventionLabCLI(timeout=90.0)

    def test_t4_w1_arctic_winter_food_vault_campaign(self) -> None:
        """T4-W1: Arctic Winter Food-Vault Campaign (arctic_permafrost, -40C, 15 kPa snow, 25 kPa bearing)."""
        with tempfile.TemporaryDirectory(prefix="t4_w1_") as tmp:
            tmp_dir = Path(tmp)
            arch_path = tmp_dir / "arctic_archive.json"

            evolve_proc, archive = self.cli.evolve(
                profile="arctic_permafrost",
                population=24,
                generations=12,
                seed=101,
                out_path=arch_path,
            )
            self.assertEqual(evolve_proc.returncode, 0, f"Arctic evolve failed: {evolve_proc.stderr}")
            self.assertIsNotNone(archive)
            assert archive is not None
            if not arch_path.is_file():
                _write_json(arch_path, archive)

            self.assertEqual(self.cli.validate("archive", arch_path).returncode, 0)
            prof_arch = _extract_profile_archive(archive, "arctic_permafrost")
            assert_zero_insect_farming(archive)
            assert_deb_constraint_domination(prof_arch["candidates"])

            rank1_qualified = [
                c for c in prof_arch["pareto_front"]
                if c["fitness"]["qualified"] and c["fitness"].get("pareto", {}).get("rank") == 1
            ]
            self.assertGreaterEqual(len(rank1_qualified), 1, "Expected >= 1 qualified rank-1 Arctic solution")
            assert_pareto_nondominated(rank1_qualified)

            # Pick top qualified rank-1 solution (highest functional output or first rank-1)
            winner = max(
                rank1_qualified,
                key=lambda c: c["fitness"]["objectives"]["functional_output"]["score"],
            )
            winner_genome_path = _write_json(tmp_dir / "arctic_winner_genome.json", winner["genome"])
            self.assertEqual(self.cli.validate("genome", winner_genome_path).returncode, 0)

            fit_path = tmp_dir / "arctic_winner_fitness.json"
            eval_proc, fitness = self.cli.evaluate(
                winner_genome_path,
                profile="arctic_permafrost",
                out_path=fit_path,
            )
            self.assertEqual(eval_proc.returncode, 0, eval_proc.stderr)
            self.assertIsNotNone(fitness)
            assert fitness is not None
            if not fit_path.is_file():
                _write_json(fit_path, fitness)
            self.assertEqual(self.cli.validate("fitness", fit_path).returncode, 0)
            assert_valid_fitness_contract(fitness, expected_profile_id="arctic_permafrost")
            assert_zero_insect_farming(fitness)

            self.assertTrue(fitness["qualified"])
            self.assertGreaterEqual(fitness["gates"]["structural_stress"]["metric"], 1.5)
            temp_c = fitness["gates"]["thermal_envelope"]["metric"]
            self.assertTrue(10.0 <= temp_c <= 30.0, f"Arctic internal temp out of [10, 30]C: {temp_c}")

            fc_path = tmp_dir / "arctic_winner_fieldcraft.json"
            fc_proc, commands = self.cli.export_fieldcraft(
                winner_genome_path,
                profile="arctic_permafrost",
                out_path=fc_path,
            )
            self.assertEqual(fc_proc.returncode, 0, fc_proc.stderr)
            validated_cmds = _assert_fieldcraft_job_valid(commands)

            temps = _extract_temperature_bcs(validated_cmds)
            self.assertTrue(any(t <= -40.0 for t in temps), f"Arctic FieldCraft missing <= -40C BC: {temps}")

            g_mag = _extract_gravity_magnitude(validated_cmds)
            units = _extract_units_system(validated_cmds)
            if "mm-t-s" in units:
                self.assertTrue(9750.0 <= g_mag <= 9850.0, f"Unexpected mm/s^2 gravity: {g_mag}")
            else:
                self.assertTrue(9.75 <= g_mag <= 9.85, f"Unexpected m/s^2 gravity: {g_mag}")

            pressures = _extract_pressure_loads(validated_cmds)
            self.assertGreater(len(pressures), 0, "Arctic FieldCraft job missing snow overburden pressure load")
            self.assertTrue(
                any(float(p.get("magnitude", 0.0)) > 0.0 for p in pressures),
                f"Expected positive snow load magnitude in {pressures}",
            )

    def test_t4_w2_equatorial_arid_thermal_dust_campaign(self) -> None:
        """T4-W2: Equatorial / Arid Thermal-Dust Campaign (+45C, 1050 W/m2 solar, 10 um dust)."""
        with tempfile.TemporaryDirectory(prefix="t4_w2_") as tmp:
            tmp_dir = Path(tmp)
            arch_path = tmp_dir / "arid_archive.json"

            evolve_proc, archive = self.cli.evolve(
                profile="equatorial_arid",
                population=24,
                generations=12,
                seed=202,
                out_path=arch_path,
            )
            self.assertEqual(evolve_proc.returncode, 0, f"Arid evolve failed: {evolve_proc.stderr}")
            self.assertIsNotNone(archive)
            assert archive is not None
            if not arch_path.is_file():
                _write_json(arch_path, archive)
            self.assertEqual(self.cli.validate("archive", arch_path).returncode, 0)

            prof_arch = _extract_profile_archive(archive, "equatorial_arid")
            assert_zero_insect_farming(archive)
            assert_deb_constraint_domination(prof_arch["candidates"])

            # Single-stage seal must fail dust_grime_abrasion; 3-stage fvmq_ptfe_eptfe must qualify
            bad_seal_path = _write_json(tmp_dir / "bad_seal.json", single_stage_dust_fail_genome())
            good_seal_path = _write_json(tmp_dir / "good_seal.json", reference_manna_vault_genome())

            bad_proc, bad_fit = self.cli.evaluate(bad_seal_path, profile="equatorial_arid")
            self.assertEqual(bad_proc.returncode, 0, bad_proc.stderr)
            self.assertIsNotNone(bad_fit)
            assert bad_fit is not None
            assert_valid_fitness_contract(bad_fit, expected_profile_id="equatorial_arid")
            self.assertFalse(bad_fit["qualified"])
            self.assertFalse(bad_fit["gates"]["dust_grime_abrasion"]["passed"])

            good_fit_path = tmp_dir / "good_seal_fitness.json"
            good_proc, good_fit = self.cli.evaluate(good_seal_path, profile="equatorial_arid", out_path=good_fit_path)
            self.assertEqual(good_proc.returncode, 0, good_proc.stderr)
            self.assertIsNotNone(good_fit)
            assert good_fit is not None
            if not good_fit_path.is_file():
                _write_json(good_fit_path, good_fit)
            self.assertEqual(self.cli.validate("fitness", good_fit_path).returncode, 0)
            assert_valid_fitness_contract(good_fit, expected_profile_id="equatorial_arid")
            self.assertTrue(good_fit["qualified"])
            self.assertTrue(good_fit["gates"]["dust_grime_abrasion"]["passed"])
            self.assertGreaterEqual(good_fit["gates"]["dust_grime_abrasion"]["metric"], 1.0)

            rank1_qualified = [
                c for c in prof_arch["pareto_front"]
                if c["fitness"]["qualified"] and c["fitness"].get("pareto", {}).get("rank") == 1
            ]
            self.assertGreaterEqual(len(rank1_qualified), 2, "Expected >= 2 rank-1 Arid trade-off candidates")
            assert_pareto_nondominated(rank1_qualified)

            for cand in rank1_qualified:
                fit = cand["fitness"]
                self.assertLessEqual(fit["gates"]["thermal_envelope"]["metric"], 30.0)
                self.assertTrue(fit["gates"]["thermal_envelope"]["passed"])
                self.assertGreaterEqual(fit["gates"]["dust_grime_abrasion"]["metric"], 1.0)
                self.assertTrue(fit["gates"]["dust_grime_abrasion"]["passed"])

            distinct_yield_mass = {
                (
                    round(c["fitness"]["objectives"]["functional_output"]["score"], 2),
                    round(c["fitness"]["objectives"]["mass_embodied_energy"]["score"], 2),
                )
                for c in rank1_qualified
            }
            self.assertGreaterEqual(len(distinct_yield_mass), 2, "Expected yield vs embodied-energy trade-offs")

    def test_t4_w3_lunar_south_pole_shielded_campaign(self) -> None:
        """T4-W3: Lunar South Pole 0.16g Shielded Campaign (1.625 m/s2, vacuum, 420 mSv/yr, 4.5 kV regolith)."""
        with tempfile.TemporaryDirectory(prefix="t4_w3_") as tmp:
            tmp_dir = Path(tmp)

            # 1. Confirm unshielded genome fails radiation_shielding on lunar_0.16g
            unshielded_path = _write_json(tmp_dir / "unshielded.json", unshielded_radiation_fail_genome())
            un_proc, un_fit = self.cli.evaluate(
                unshielded_path,
                profile="lunar_martian",
                preset="lunar_0.16g",
            )
            self.assertEqual(un_proc.returncode, 0, un_proc.stderr)
            self.assertIsNotNone(un_fit)
            assert un_fit is not None
            assert_valid_fitness_contract(un_fit, expected_profile_id="lunar_martian")
            self.assertFalse(un_fit["qualified"])
            self.assertFalse(un_fit["gates"]["radiation_shielding"]["passed"])
            self.assertGreater(un_fit["gates"]["radiation_shielding"]["metric"], 50.0)

            # 2. Run evolution on lunar_0.16g
            arch_path = tmp_dir / "lunar_archive.json"
            ev_proc, archive = self.cli.evolve(
                profile="lunar_martian",
                preset="lunar_0.16g",
                population=24,
                generations=12,
                seed=303,
                out_path=arch_path,
            )
            self.assertEqual(ev_proc.returncode, 0, f"Lunar evolve failed: {ev_proc.stderr}")
            self.assertIsNotNone(archive)
            assert archive is not None
            if not arch_path.is_file():
                _write_json(arch_path, archive)
            self.assertEqual(self.cli.validate("archive", arch_path).returncode, 0)

            prof_arch = _extract_profile_archive(archive, "lunar_martian", preset="lunar_0.16g")
            assert_zero_insect_farming(archive)
            assert_deb_constraint_domination(prof_arch["candidates"])

            rank1_qualified = [
                c for c in prof_arch["pareto_front"]
                if c["fitness"]["qualified"] and c["fitness"].get("pareto", {}).get("rank") == 1
            ]
            self.assertGreaterEqual(len(rank1_qualified), 1, "Expected >= 1 qualified rank-1 Lunar candidate")
            assert_pareto_nondominated(rank1_qualified)

            winner = max(
                rank1_qualified,
                key=lambda c: c["fitness"]["objectives"]["functional_output"]["score"],
            )
            self.assertGreater(
                float(winner["genome"]["parameters"]["regolith_shield_thickness_m"]),
                0.0,
                "Winning Lunar candidate must include regolith radiation shielding",
            )

            win_genome_path = _write_json(tmp_dir / "lunar_winner_genome.json", winner["genome"])
            self.assertEqual(self.cli.validate("genome", win_genome_path).returncode, 0)

            win_fit_path = tmp_dir / "lunar_winner_fitness.json"
            eval_proc, win_fit = self.cli.evaluate(
                win_genome_path,
                profile="lunar_martian",
                preset="lunar_0.16g",
                out_path=win_fit_path,
            )
            self.assertEqual(eval_proc.returncode, 0, eval_proc.stderr)
            self.assertIsNotNone(win_fit)
            assert win_fit is not None
            if not win_fit_path.is_file():
                _write_json(win_fit_path, win_fit)
            self.assertEqual(self.cli.validate("fitness", win_fit_path).returncode, 0)
            assert_valid_fitness_contract(win_fit, expected_profile_id="lunar_martian")

            self.assertTrue(win_fit["qualified"])
            self.assertTrue(win_fit["gates"]["radiation_shielding"]["passed"])
            self.assertLessEqual(win_fit["gates"]["radiation_shielding"]["metric"], 50.0)
            self.assertTrue(win_fit["gates"]["dust_grime_abrasion"]["passed"])

            fc_proc, commands = self.cli.export_fieldcraft(
                win_genome_path,
                profile="lunar_martian",
                preset="lunar_0.16g",
                out_path=tmp_dir / "lunar_fc.json",
            )
            self.assertEqual(fc_proc.returncode, 0, fc_proc.stderr)
            validated_cmds = _assert_fieldcraft_job_valid(commands)

            g_mag = _extract_gravity_magnitude(validated_cmds)
            units = _extract_units_system(validated_cmds)
            if "mm-t-s" in units:
                self.assertTrue(1600.0 <= g_mag <= 1650.0, f"Unexpected Lunar mm/s^2 gravity: {g_mag}")
            else:
                self.assertTrue(1.60 <= g_mag <= 1.65, f"Unexpected Lunar m/s^2 gravity: {g_mag}")

            temps = _extract_temperature_bcs(validated_cmds)
            self.assertTrue(any(t <= -170.0 for t in temps), f"Lunar FieldCraft missing cryogenic BC <= -170C: {temps}")

    def test_t4_w4_martian_planitia_038g_campaign(self) -> None:
        """T4-W4: Martian Planitia 0.38g Campaign (3.721 m/s2, 0.61 kPa, 240 mSv/yr) + Lunar cross-eval."""
        with tempfile.TemporaryDirectory(prefix="t4_w4_") as tmp:
            tmp_dir = Path(tmp)
            arch_path = tmp_dir / "mars_archive.json"

            ev_proc, archive = self.cli.evolve(
                profile="lunar_martian",
                preset="martian_0.38g",
                population=24,
                generations=12,
                seed=404,
                out_path=arch_path,
            )
            self.assertEqual(ev_proc.returncode, 0, f"Mars evolve failed: {ev_proc.stderr}")
            self.assertIsNotNone(archive)
            assert archive is not None
            if not arch_path.is_file():
                _write_json(arch_path, archive)
            self.assertEqual(self.cli.validate("archive", arch_path).returncode, 0)

            prof_arch = _extract_profile_archive(archive, "lunar_martian", preset="martian_0.38g")
            assert_zero_insect_farming(archive)
            assert_deb_constraint_domination(prof_arch["candidates"])

            rank1_qualified = [
                c for c in prof_arch["pareto_front"]
                if c["fitness"]["qualified"] and c["fitness"].get("pareto", {}).get("rank") == 1
            ]
            self.assertGreaterEqual(len(rank1_qualified), 1, "Expected >= 1 qualified rank-1 Martian candidate")
            assert_pareto_nondominated(rank1_qualified)

            # Cross-evaluate identical shielded genome under Lunar (0.16g) vs Martian (0.38g)
            lunar_genome = shielded_lunar_genome(genome_id="mv-119-t4-w4-xcheck")
            genome_path = _write_json(tmp_dir / "shielded.json", lunar_genome)
            self.assertEqual(self.cli.validate("genome", genome_path).returncode, 0)

            lunar_fit_path = tmp_dir / "fit_lunar.json"
            mars_fit_path = tmp_dir / "fit_mars.json"

            l_proc, lunar_fit = self.cli.evaluate(
                genome_path,
                profile="lunar_martian",
                preset="lunar_0.16g",
                out_path=lunar_fit_path,
            )
            m_proc, mars_fit = self.cli.evaluate(
                genome_path,
                profile="lunar_martian",
                preset="martian_0.38g",
                out_path=mars_fit_path,
            )
            self.assertEqual(l_proc.returncode, 0, l_proc.stderr)
            self.assertEqual(m_proc.returncode, 0, m_proc.stderr)
            self.assertIsNotNone(lunar_fit)
            self.assertIsNotNone(mars_fit)
            assert lunar_fit is not None and mars_fit is not None

            if not lunar_fit_path.is_file():
                _write_json(lunar_fit_path, lunar_fit)
            if not mars_fit_path.is_file():
                _write_json(mars_fit_path, mars_fit)
            self.assertEqual(self.cli.validate("fitness", lunar_fit_path).returncode, 0)
            self.assertEqual(self.cli.validate("fitness", mars_fit_path).returncode, 0)
            assert_valid_fitness_contract(lunar_fit, expected_profile_id="lunar_martian")
            assert_valid_fitness_contract(mars_fit, expected_profile_id="lunar_martian")

            # 2.29x higher Martian gravity increases structural/bearing stress -> strictly lower structural FoS
            self.assertLess(
                mars_fit["gates"]["structural_stress"]["metric"],
                lunar_fit["gates"]["structural_stress"]["metric"],
                "Higher Martian gravity (3.721 vs 1.625 m/s2) must reduce structural FoS / bearing margin",
            )
            # Lower Martian unshielded radiation (240 vs 420 mSv/yr) -> lower shielded dose
            self.assertLess(
                mars_fit["gates"]["radiation_shielding"]["metric"],
                lunar_fit["gates"]["radiation_shielding"]["metric"],
            )

    def test_t4_w5_full_cdp_lab_roundtrip_and_cli_parity(self) -> None:
        """T4-W5: Full headless Chromium CDP /lab/ campaign across all 4 regimes, JS evolve, export, and CLI parity."""
        with tempfile.TemporaryDirectory(prefix="t4_w5_") as tmp:
            tmp_dir = Path(tmp)
            dl_dir = tmp_dir / "downloads"

            with LocalStaticServer(REPO_ROOT) as srv, HeadlessCDPSession(
                download_dir=dl_dir, viewport=(1440, 900)
            ) as cdp:
                cdp.navigate(f"{srv.base_url}/lab/", wait_idle_s=1.0)
                cdp.assert_clean_runtime()
                cdp.wait_for(
                    "document.body.innerText.length > 100 && "
                    "(/pareto|gate|structural|thermal|radiation|dust/i.test(document.body.innerText))",
                    timeout=15.0,
                )

                # Switch across all 4 regimes in sequence
                for prof, preset in (
                    ("arctic_permafrost", None),
                    ("equatorial_arid", None),
                    ("lunar_martian", "lunar_0.16g"),
                    ("lunar_martian", "martian_0.38g"),
                ):
                    _cdp_select_profile(cdp, prof, preset=preset)

                # Run live JS evolution under active martian_0.38g regime
                active_profile = "lunar_martian"
                active_preset = "martian_0.38g"
                _cdp_run_live_evolution(cdp)
                _cdp_select_qualified_candidate(cdp)
                exported_path, exported_genome = _cdp_export_genome_json(cdp, tmp_dir)

                validate_with_schema(exported_genome, "genome.schema.json")
                assert_zero_insect_farming(exported_genome)

                js_fitness = _cdp_evaluate_with_lab_engine(
                    cdp,
                    exported_genome,
                    profile_id=active_profile,
                    preset=active_preset,
                )

                cdp.assert_clean_runtime()
                cdp.assert_zero_external_requests(allowed_host="127.0.0.1")

            # Python CLI validate -> evaluate -> parity -> FieldCraft export
            val_proc = self.cli.validate("genome", exported_path)
            self.assertEqual(val_proc.returncode, 0, f"Exported genome failed CLI validate: {val_proc.stderr}")

            fit_out = tmp_dir / "py_fitness.json"
            eval_proc, py_fitness = self.cli.evaluate(
                exported_path,
                profile=active_profile,
                preset=active_preset,
                out_path=fit_out,
            )
            self.assertEqual(eval_proc.returncode, 0, f"CLI evaluate failed: {eval_proc.stderr}")
            self.assertIsNotNone(py_fitness)
            assert py_fitness is not None
            if not fit_out.is_file():
                _write_json(fit_out, py_fitness)
            self.assertEqual(self.cli.validate("fitness", fit_out).returncode, 0)

            assert_valid_fitness_contract(py_fitness, expected_profile_id=active_profile)
            assert_zero_insect_farming(py_fitness)
            assert_fitness_parity(js_fitness, py_fitness, rel_tol=1e-4)

            fc_out = tmp_dir / "fieldcraft_roundtrip.json"
            fc_proc, commands = self.cli.export_fieldcraft(
                exported_path,
                profile=active_profile,
                preset=active_preset,
                out_path=fc_out,
            )
            self.assertEqual(fc_proc.returncode, 0, f"FieldCraft export failed: {fc_proc.stderr}")
            validated_cmds = _assert_fieldcraft_job_valid(commands)

            g_mag = _extract_gravity_magnitude(validated_cmds)
            units = _extract_units_system(validated_cmds)
            if "mm-t-s" in units:
                self.assertTrue(3680.0 <= g_mag <= 3760.0, f"Unexpected Martian mm/s^2 gravity: {g_mag}")
            else:
                self.assertTrue(3.68 <= g_mag <= 3.76, f"Unexpected Martian m/s^2 gravity: {g_mag}")


if __name__ == "__main__":
    unittest.main()
