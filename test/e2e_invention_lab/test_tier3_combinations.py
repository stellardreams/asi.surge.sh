"""Tier 3 E2E tests: Cross-feature pairwise combinations (T3-01 .. T3-08)."""

from __future__ import annotations

import json
import math
import re
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from test.e2e_invention_lab.cdp_driver import HeadlessCDPSession, LocalStaticServer
from test.e2e_invention_lab.fixtures import reference_manna_vault_genome, shielded_lunar_genome
from test.e2e_invention_lab.harness import (
    LAB_DIR,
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

ROOT_NAV_HTML_FILES: tuple[str, ...] = (
    "index.html",
    "amu.html",
    "effort.html",
    "imagine.html",
    "plans.html",
    "governance-requirements.html",
)


def _write_json(path: Path, payload: Any) -> Path:
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def _extract_profile_archive(
    archive: dict[str, Any],
    profile_id: str,
    preset: str | None = None,
) -> dict[str, Any]:
    """Validate archive.json and return the ProfileArchive matching profile_id/preset."""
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
    """Verify declarative FieldCraft JSON command array structure and required steps."""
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
            raise AssertionError(f"FieldCraft item[{idx}] missing valid 'command': {item!r}")
        if not isinstance(params, dict):
            raise AssertionError(f"FieldCraft item[{idx}] missing 'params' dict: {item!r}")
        cmd_names.add(cmd)

    missing = [req for req in REQUIRED_FIELDCRAFT_COMMANDS if req not in cmd_names]
    if missing:
        raise AssertionError(f"FieldCraft job missing required command(s): {missing}; got={sorted(cmd_names)}")
    return commands


def _extract_units_system(commands: list[dict[str, Any]]) -> str:
    for item in commands:
        if item["command"] == "model.units":
            return str(item["params"].get("system", ""))
    return ""


def _extract_gravity_magnitude(commands: list[dict[str, Any]]) -> float:
    for item in commands:
        if item["command"] == "model.load.create":
            params = item["params"]
            if params.get("type") == "gravity" and isinstance(params.get("acceleration"), list):
                vec = [float(x) for x in params["acceleration"]]
                return math.sqrt(sum(v * v for v in vec))
    raise AssertionError("No gravity model.load.create command found in FieldCraft job")


def _extract_temperature_bcs(commands: list[dict[str, Any]]) -> list[float]:
    temps: list[float] = []
    for item in commands:
        if item["command"] == "model.boundary_condition.create":
            params = item["params"]
            if params.get("type") == "temperature" and isinstance(params.get("value"), (int, float)):
                temps.append(float(params["value"]))
    return temps


def _extract_pressure_loads(commands: list[dict[str, Any]]) -> list[dict[str, Any]]:
    loads: list[dict[str, Any]] = []
    for item in commands:
        if item["command"] == "model.load.create":
            params = item["params"]
            if params.get("type") == "pressure":
                loads.append(params)
    return loads


def _cdp_select_profile(
    cdp: HeadlessCDPSession,
    profile_id: str,
    preset: str | None = None,
) -> None:
    """Switch active environment profile (and optional sub-preset) via accessible DOM controls."""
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
                return {{ kind: 'select', value: opt.value, text: opt.textContent.trim() }};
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
              return {{ kind: 'select', value: opt.value, text: opt.textContent.trim() }};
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
        if (profFirst) {{
          return {{ ok: true, step: 'profile', detail: profFirst }};
        }}
        const directPreset = triggerSelect(presetTokens, preset, true, false);
        if (directPreset) {{
          return {{ ok: true, step: 'direct-preset', detail: directPreset }};
        }}
      }}
      const profRes = triggerSelect(profileTokens, profileId, false, Boolean(preset));
      if (!profRes) {{
        return {{ ok: false, reason: 'No profile control matched ' + profileId }};
      }}
      return {{ ok: true, step: 'profile', detail: profRes }};
    }})()
    """
    res = cdp.eval_js(script)
    if not isinstance(res, dict) or not res.get("ok"):
        raise AssertionError(f"Failed to select profile={profile_id!r}, preset={preset!r}: {res!r}")

    cdp.drain_events(0.25)

    # If a sub-preset selector exists after selecting lunar_martian, select the preset now.
    if preset and res.get("step") == "profile":
        preset_script = f"""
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
        cdp.eval_js(preset_script)
        cdp.drain_events(0.25)

    expected_hints = {
        ("arctic_permafrost", None): ["arctic", "-40", "9.8"],
        ("equatorial_arid", None): ["arid", "equatorial", "45"],
        ("lunar_martian", "lunar_0.16g"): ["0.16", "1.625", "420"],
        ("lunar_martian", "martian_0.38g"): ["mars", "0.38", "3.721", "240"],
    }.get((profile_id, preset), [profile_id])
    hint_js = json.dumps(expected_hints)
    cdp.wait_for(
        f"{hint_js}.some(h => document.body.innerText.toLowerCase().includes(h.toLowerCase()))",
        timeout=10.0,
    )


def _cdp_run_live_evolution(cdp: HeadlessCDPSession) -> None:
    """Click the live JS evolution trigger button and wait for evolution output."""
    before_text = cdp.eval_js("document.body.innerText") or ""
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
    after_text = cdp.eval_js("document.body.innerText") or ""
    if not after_text.strip() or (after_text == before_text and "generation" not in after_text.lower()):
        raise AssertionError("Live evolution click produced no observable DOM state or generation telemetry")


def _cdp_select_qualified_candidate(cdp: HeadlessCDPSession) -> None:
    """Select a qualified candidate row/card in the UI if selectable."""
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
    """Trigger genome.json export in /lab/ and return (file_path, parsed_genome_dict)."""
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

    # Fallback check: inline JSON export preview (<pre>, <code>, <textarea>)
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
        raise AssertionError("Triggered genome export in /lab/ but neither a .json download nor inline genome JSON appeared")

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
    """Evaluate exported genome via /lab/engine.js and /lab/data/environments.json inside Chromium."""
    script = f"""
    (async () => {{
      const genome = {json.dumps(genome)};
      const profileId = {json.dumps(profile_id)};
      const preset = {json.dumps(preset)};

      const resp = await fetch('/lab/data/environments.json');
      if (!resp.ok) {{
        throw new Error('Failed to fetch /lab/data/environments.json: ' + resp.status);
      }}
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
      if (!env) {{
        throw new Error('Environment not found in /lab/data/environments.json: ' + profileId);
      }}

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
            // Try next candidate export / signature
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


class TestTier3Combinations(unittest.TestCase):
    """Tier 3: Cross-feature pairwise combinations (8 tests: T3-01 .. T3-08)."""

    def setUp(self) -> None:
        self.cli = InventionLabCLI()

    def test_t3_01_same_genome_across_all_four_regimes(self) -> None:
        """T3-01 (E1 x E2 x E4): Unshielded reference genome passes terrestrial radiation, fails Lunar/Martian."""
        genome = reference_manna_vault_genome(genome_id="mv-119-t3-01")
        with tempfile.TemporaryDirectory(prefix="t3_01_") as tmp:
            tmp_dir = Path(tmp)
            genome_path = _write_json(tmp_dir / "genome.json", genome)

            val_proc = self.cli.validate("genome", genome_path)
            self.assertEqual(val_proc.returncode, 0, f"genome validation failed: {val_proc.stderr}")

            regimes: list[tuple[str, str | None, bool]] = [
                ("arctic_permafrost", None, True),
                ("equatorial_arid", None, True),
                ("lunar_martian", "lunar_0.16g", False),
                ("lunar_martian", "martian_0.38g", False),
            ]
            results: dict[str, dict[str, Any]] = {}
            for profile, preset, expect_rad_pass in regimes:
                tag = preset or profile
                out_path = tmp_dir / f"fitness_{tag}.json"
                proc, fitness = self.cli.evaluate(
                    genome_path,
                    profile=profile,
                    preset=preset,
                    out_path=out_path,
                )
                self.assertEqual(proc.returncode, 0, f"evaluate failed for {tag}: {proc.stderr}")
                self.assertIsNotNone(fitness, f"No JSON fitness emitted for {tag}")
                assert fitness is not None

                if not out_path.is_file():
                    _write_json(out_path, fitness)
                fit_val = self.cli.validate("fitness", out_path)
                self.assertEqual(fit_val.returncode, 0, f"fitness validate failed for {tag}: {fit_val.stderr}")

                assert_valid_fitness_contract(fitness, expected_profile_id=profile)
                rad_gate = fitness["gates"]["radiation_shielding"]
                if expect_rad_pass:
                    self.assertTrue(rad_gate["passed"], f"Expected radiation pass on {tag}: {rad_gate}")
                    self.assertLessEqual(rad_gate["metric"], 50.0)
                else:
                    self.assertFalse(rad_gate["passed"], f"Expected radiation fail on {tag}: {rad_gate}")
                    self.assertGreater(rad_gate["metric"], 50.0)
                    self.assertFalse(fitness["qualified"], f"Expected disqualification on {tag}")
                    self.assertTrue(fitness["disqualification_reasons"])
                results[tag] = fitness

            # Lunar unshielded dose (420 mSv/yr) must exceed Martian unshielded dose (240 mSv/yr)
            self.assertGreater(
                results["lunar_0.16g"]["gates"]["radiation_shielding"]["metric"],
                results["martian_0.38g"]["gates"]["radiation_shielding"]["metric"],
            )

    def test_t3_02_nsga2_evolution_adapts_per_environment(self) -> None:
        """T3-02 (E2 x E4 x E6): NSGA-II + survival gates adapt evolved rank-1 fronts to each profile."""
        with tempfile.TemporaryDirectory(prefix="t3_02_") as tmp:
            tmp_dir = Path(tmp)
            runs: list[tuple[str, str | None]] = [
                ("arctic_permafrost", None),
                ("equatorial_arid", None),
                ("lunar_martian", "lunar_0.16g"),
            ]
            rank1_by_profile: dict[str, list[dict[str, Any]]] = {}

            for profile, preset in runs:
                tag = preset or profile
                arch_path = tmp_dir / f"archive_{tag}.json"
                proc, archive = self.cli.evolve(
                    profile=profile,
                    preset=preset,
                    population=24,
                    generations=10,
                    seed=77,
                    out_path=arch_path,
                )
                self.assertEqual(proc.returncode, 0, f"evolve failed on {tag}: {proc.stderr}")
                self.assertIsNotNone(archive)
                assert archive is not None
                if not arch_path.is_file():
                    _write_json(arch_path, archive)

                val_proc = self.cli.validate("archive", arch_path)
                self.assertEqual(val_proc.returncode, 0, f"archive validate failed on {tag}: {val_proc.stderr}")

                prof_arch = _extract_profile_archive(archive, profile, preset=preset)
                candidates = prof_arch["candidates"]
                self.assertGreater(len(candidates), 0)
                assert_deb_constraint_domination(candidates)
                assert_zero_insect_farming(prof_arch)

                rank1_qualified = [
                    c for c in prof_arch["pareto_front"]
                    if c["fitness"]["qualified"] and c["fitness"].get("pareto", {}).get("rank") == 1
                ]
                self.assertGreaterEqual(
                    len(rank1_qualified),
                    1,
                    f"Expected >= 1 qualified rank-1 survivor for {tag}",
                )
                rank1_by_profile[tag] = rank1_qualified

            # Lunar survivors must evolve positive regolith shielding to survive 420 mSv/yr radiation
            lunar_shields = [
                float(c["genome"]["parameters"]["regolith_shield_thickness_m"])
                for c in rank1_by_profile["lunar_0.16g"]
            ]
            self.assertTrue(all(s > 0.0 for s in lunar_shields), f"Unshielded Lunar rank-1: {lunar_shields}")

            lunar_mean_areal = sum(
                c["fitness"]["descriptors"]["shell_areal_density_g_cm2"]
                for c in rank1_by_profile["lunar_0.16g"]
            ) / len(rank1_by_profile["lunar_0.16g"])
            arctic_mean_areal = sum(
                c["fitness"]["descriptors"]["shell_areal_density_g_cm2"]
                for c in rank1_by_profile["arctic_permafrost"]
            ) / len(rank1_by_profile["arctic_permafrost"])
            self.assertGreater(
                lunar_mean_areal,
                arctic_mean_areal,
                "Lunar regolith-shielded front should have higher areal density than Arctic front",
            )

            # Arid survivors must pass dust_grime_abrasion and thermal_envelope
            for cand in rank1_by_profile["equatorial_arid"]:
                fit = cand["fitness"]
                self.assertTrue(fit["gates"]["dust_grime_abrasion"]["passed"])
                self.assertGreaterEqual(fit["gates"]["dust_grime_abrasion"]["metric"], 1.0)
                self.assertTrue(fit["gates"]["thermal_envelope"]["passed"])
                self.assertLessEqual(fit["gates"]["thermal_envelope"]["metric"], 30.0)

    def test_t3_03_fieldcraft_adapter_across_all_three_profiles(self) -> None:
        """T3-03 (E1 x E2 x E3): FieldCraft adapter emits valid jobs reflecting gravity, thermal, and load per profile."""
        genome = shielded_lunar_genome(genome_id="mv-119-t3-03")
        with tempfile.TemporaryDirectory(prefix="t3_03_") as tmp:
            tmp_dir = Path(tmp)
            genome_path = _write_json(tmp_dir / "genome.json", genome)
            self.assertEqual(self.cli.validate("genome", genome_path).returncode, 0)

            jobs: dict[str, list[dict[str, Any]]] = {}
            for profile, preset in (
                ("arctic_permafrost", None),
                ("equatorial_arid", None),
                ("lunar_martian", "lunar_0.16g"),
            ):
                tag = preset or profile
                out_path = tmp_dir / f"fc_{tag}.json"
                proc, commands = self.cli.export_fieldcraft(
                    genome_path,
                    profile=profile,
                    preset=preset,
                    out_path=out_path,
                )
                self.assertEqual(proc.returncode, 0, f"export_fieldcraft failed for {tag}: {proc.stderr}")
                jobs[tag] = _assert_fieldcraft_job_valid(commands)

            g_arctic = _extract_gravity_magnitude(jobs["arctic_permafrost"])
            g_arid = _extract_gravity_magnitude(jobs["equatorial_arid"])
            g_lunar = _extract_gravity_magnitude(jobs["lunar_0.16g"])
            self.assertAlmostEqual(g_arctic, g_arid, delta=g_arctic * 0.01)
            # Earth (9.80665) / Lunar (1.625) ~= 6.03486
            self.assertAlmostEqual(g_arctic / g_lunar, 9.80665 / 1.625, delta=0.1)

            units_arctic = _extract_units_system(jobs["arctic_permafrost"])
            if "mm-t-s" in units_arctic:
                self.assertTrue(9750.0 <= g_arctic <= 9850.0, f"Unexpected Arctic mm/s^2 gravity: {g_arctic}")
                self.assertTrue(1600.0 <= g_lunar <= 1650.0, f"Unexpected Lunar mm/s^2 gravity: {g_lunar}")

            temps_arctic = _extract_temperature_bcs(jobs["arctic_permafrost"])
            temps_arid = _extract_temperature_bcs(jobs["equatorial_arid"])
            temps_lunar = _extract_temperature_bcs(jobs["lunar_0.16g"])
            self.assertTrue(any(t <= -40.0 for t in temps_arctic), f"Arctic temps missing <= -40C: {temps_arctic}")
            self.assertTrue(any(t >= 40.0 for t in temps_arid), f"Arid temps missing >= 40C: {temps_arid}")
            self.assertTrue(any(t <= -170.0 for t in temps_lunar), f"Lunar temps missing <= -170C: {temps_lunar}")

            # Verify Arctic includes snow overburden load differentiating it from Arid
            pressures_arctic = _extract_pressure_loads(jobs["arctic_permafrost"])
            pressures_arid = _extract_pressure_loads(jobs["equatorial_arid"])
            self.assertGreater(len(pressures_arctic), 0, "Expected pressure loads in Arctic FieldCraft job")
            total_p_arctic = sum(float(p.get("magnitude", 0.0)) for p in pressures_arctic)
            total_p_arid = sum(float(p.get("magnitude", 0.0)) for p in pressures_arid)
            self.assertGreater(
                total_p_arctic,
                total_p_arid,
                f"Arctic pressure ({total_p_arctic}) should exceed Arid ({total_p_arid}) due to 15 kPa snow load",
            )

    def test_t3_04_pareto_front_tradeoffs_and_survivor_domination(self) -> None:
        """T3-04 (E4 x E5 x E6): Rank-1 Pareto front on equatorial_arid consists strictly of non-dominated survivors."""
        with tempfile.TemporaryDirectory(prefix="t3_04_") as tmp:
            tmp_dir = Path(tmp)
            arch_path = tmp_dir / "arid_archive.json"
            proc, archive = self.cli.evolve(
                profile="equatorial_arid",
                population=28,
                generations=10,
                seed=304,
                out_path=arch_path,
            )
            self.assertEqual(proc.returncode, 0, f"evolve failed: {proc.stderr}")
            self.assertIsNotNone(archive)
            assert archive is not None
            if not arch_path.is_file():
                _write_json(arch_path, archive)

            prof_arch = _extract_profile_archive(archive, "equatorial_arid")
            candidates = prof_arch["candidates"]
            rank1 = [c for c in prof_arch["pareto_front"] if c["fitness"].get("pareto", {}).get("rank") == 1]

            self.assertGreaterEqual(len(rank1), 2, "Expected >= 2 rank-1 solutions to verify pairwise trade-offs")
            for cand in rank1:
                fit = cand["fitness"]
                assert_valid_fitness_contract(fit, expected_profile_id="equatorial_arid", require_pareto=True)
                self.assertTrue(fit["qualified"], f"Rank-1 candidate must be qualified: {fit['genome_id']}")
                for gate_name, gate in fit["gates"].items():
                    self.assertTrue(gate["passed"], f"Rank-1 candidate failed gate {gate_name}")

            assert_pareto_nondominated(rank1)
            assert_deb_constraint_domination(candidates)
            assert_zero_insect_farming(archive)

            distinct_vectors = {
                (
                    round(c["fitness"]["objectives"]["mass_embodied_energy"]["score"], 3),
                    round(c["fitness"]["objectives"]["fabrication_time_hr"]["value"], 3),
                    round(c["fitness"]["objectives"]["durability_mtbf_hr"]["value"], 3),
                    round(c["fitness"]["objectives"]["functional_output"]["score"], 3),
                )
                for c in rank1
            }
            self.assertGreaterEqual(len(distinct_vectors), 2, "Expected genuine multi-objective trade-off spread")

    def test_t3_05_static_archive_parity_with_lab_ui(self) -> None:
        """T3-05 (E1 x E6 x E7): Static manna_vault_archive.json validates and matches /lab/ UI display."""
        archive_path = LAB_DIR / "data" / "manna_vault_archive.json"
        self.assertTrue(archive_path.is_file(), f"Missing static archive: {archive_path}")

        archive = load_strict_json(archive_path)
        val_proc = self.cli.validate("archive", archive_path)
        self.assertEqual(val_proc.returncode, 0, f"Archive CLI validation failed: {val_proc.stderr}")
        validate_with_schema(archive, "archive.schema.json")
        assert_zero_insect_farming(archive)

        for req_profile in ("arctic_permafrost", "equatorial_arid", "lunar_martian"):
            prof_arch = _extract_profile_archive(archive, req_profile)
            self.assertGreater(len(prof_arch["pareto_front"]), 0, f"Empty pareto_front for {req_profile}")

        with LocalStaticServer(REPO_ROOT) as srv, HeadlessCDPSession() as cdp:
            cdp.navigate(f"{srv.base_url}/lab/", wait_idle_s=1.0)
            cdp.assert_clean_runtime()
            cdp.wait_for(
                "document.body.innerText.length > 100 && "
                "(/arctic|equatorial|lunar|manna/i.test(document.body.innerText))",
                timeout=15.0,
            )

            # Verify default & switched profiles display exact archive genome_ids and metrics
            for profile_id, preset in (
                ("arctic_permafrost", None),
                ("equatorial_arid", None),
                ("lunar_martian", "lunar_0.16g"),
            ):
                _cdp_select_profile(cdp, profile_id, preset=preset)
                prof_arch = _extract_profile_archive(archive, profile_id, preset=preset)
                front = prof_arch["pareto_front"]
                expected_ids = [c["genome"]["genome_id"] for c in front]

                dom_snapshot = cdp.eval_js(
                    f"""
                    (() => {{
                      const ids = {json.dumps(expected_ids)};
                      const bodyText = document.body.innerText || '';
                      const attrIds = Array.from(document.querySelectorAll('[data-genome-id]'))
                        .map(el => el.dataset.genomeId);
                      const matched = ids.filter(id => bodyText.includes(id) || attrIds.includes(id));
                      return {{ matched, bodyLen: bodyText.length }};
                    }})()
                    """
                )
                self.assertTrue(
                    dom_snapshot["matched"],
                    f"No archive genome_id from {profile_id} rendered in /lab/ DOM (expected one of {expected_ids[:5]})",
                )

                # Verify top candidate's FoS or objective telemetry is rendered accurately
                top_cand = front[0]
                fos_val = top_cand["fitness"]["gates"]["structural_stress"]["metric"]
                fos_str_1 = f"{fos_val:.1f}"
                fos_str_2 = f"{fos_val:.2f}"
                rendered_text = cdp.eval_js("document.body.innerText") or ""
                self.assertTrue(
                    fos_str_1 in rendered_text or fos_str_2 in rendered_text or str(round(fos_val)) in rendered_text,
                    f"Expected top candidate FoS ({fos_str_2}) in rendered UI for {profile_id}",
                )

            cdp.assert_clean_runtime()
            cdp.assert_zero_external_requests(allowed_host="127.0.0.1")

    def test_t3_06_lab_profile_switch_evolve_export_cli_parity(self) -> None:
        """T3-06 (E2 x E5 x E7): /lab/ profile switch + live JS evolution -> genome.json -> Python CLI parity."""
        with tempfile.TemporaryDirectory(prefix="t3_06_") as tmp:
            tmp_dir = Path(tmp)
            dl_dir = tmp_dir / "downloads"

            with LocalStaticServer(REPO_ROOT) as srv, HeadlessCDPSession(download_dir=dl_dir) as cdp:
                cdp.navigate(f"{srv.base_url}/lab/", wait_idle_s=1.0)
                cdp.assert_clean_runtime()
                cdp.wait_for("document.body.innerText.length > 100", timeout=15.0)

                _cdp_select_profile(cdp, "lunar_martian", preset="lunar_0.16g")
                _cdp_run_live_evolution(cdp)
                _cdp_select_qualified_candidate(cdp)
                exported_path, exported_genome = _cdp_export_genome_json(cdp, tmp_dir)

                validate_with_schema(exported_genome, "genome.schema.json")
                assert_zero_insect_farming(exported_genome)

                js_fitness = _cdp_evaluate_with_lab_engine(
                    cdp,
                    exported_genome,
                    profile_id="lunar_martian",
                    preset="lunar_0.16g",
                )

                cdp.assert_clean_runtime()
                cdp.assert_zero_external_requests(allowed_host="127.0.0.1")

            # Pipe exported genome.json through Python CLI validate & evaluate
            val_proc = self.cli.validate("genome", exported_path)
            self.assertEqual(val_proc.returncode, 0, f"Exported genome failed CLI validate: {val_proc.stderr}")

            eval_out = tmp_dir / "py_fitness.json"
            eval_proc, py_fitness = self.cli.evaluate(
                exported_path,
                profile="lunar_martian",
                preset="lunar_0.16g",
                out_path=eval_out,
            )
            self.assertEqual(eval_proc.returncode, 0, f"CLI evaluate failed: {eval_proc.stderr}")
            self.assertIsNotNone(py_fitness)
            assert py_fitness is not None

            assert_valid_fitness_contract(py_fitness, expected_profile_id="lunar_martian")
            assert_fitness_parity(js_fitness, py_fitness, rel_tol=1e-4)

    def test_t3_07_playground_to_cli_to_fieldcraft_chain(self) -> None:
        """T3-07 (E3 x E6 x E7): Browser evolution -> genome.json export -> Python CLI evaluate -> FieldCraft job."""
        with tempfile.TemporaryDirectory(prefix="t3_07_") as tmp:
            tmp_dir = Path(tmp)
            dl_dir = tmp_dir / "downloads"

            with LocalStaticServer(REPO_ROOT) as srv, HeadlessCDPSession(download_dir=dl_dir) as cdp:
                cdp.navigate(f"{srv.base_url}/lab/", wait_idle_s=1.0)
                cdp.assert_clean_runtime()
                cdp.wait_for("document.body.innerText.length > 100", timeout=15.0)

                _cdp_select_profile(cdp, "arctic_permafrost")
                _cdp_run_live_evolution(cdp)
                _cdp_select_qualified_candidate(cdp)
                exported_path, exported_genome = _cdp_export_genome_json(cdp, tmp_dir)

                cdp.assert_clean_runtime()
                cdp.assert_zero_external_requests(allowed_host="127.0.0.1")

            validate_with_schema(exported_genome, "genome.schema.json")
            self.assertEqual(self.cli.validate("genome", exported_path).returncode, 0)

            eval_proc, py_fitness = self.cli.evaluate(
                exported_path,
                profile="arctic_permafrost",
                out_path=tmp_dir / "fitness.json",
            )
            self.assertEqual(eval_proc.returncode, 0, eval_proc.stderr)
            self.assertIsNotNone(py_fitness)
            assert py_fitness is not None
            assert_valid_fitness_contract(py_fitness, expected_profile_id="arctic_permafrost")

            fc_out = tmp_dir / "fieldcraft_job.json"
            fc_proc, commands = self.cli.export_fieldcraft(
                exported_path,
                profile="arctic_permafrost",
                out_path=fc_out,
            )
            self.assertEqual(fc_proc.returncode, 0, f"FieldCraft export failed: {fc_proc.stderr}")
            validated_cmds = _assert_fieldcraft_job_valid(commands)
            temps = _extract_temperature_bcs(validated_cmds)
            self.assertTrue(any(t <= -40.0 for t in temps), f"Expected Arctic <= -40C BC, got {temps}")

    def test_t3_08_site_nav_and_surgeignore_deployment_safety(self) -> None:
        """T3-08 (E1 x E5 x E7): Root <nav> links to /lab/ and .surgeignore excludes backend/tests while deploying lab/."""
        surgeignore_path = REPO_ROOT / ".surgeignore"
        self.assertTrue(surgeignore_path.is_file(), f"Missing .surgeignore at {surgeignore_path}")
        raw_lines = surgeignore_path.read_text(encoding="utf-8").splitlines()
        ignored_entries = {
            line.strip().rstrip("/")
            for line in raw_lines
            if line.strip() and not line.strip().startswith("#")
        }

        for must_ignore in ("invention_lab", "schemas", "test"):
            self.assertIn(
                must_ignore,
                ignored_entries,
                f".surgeignore must exclude {must_ignore!r} from static Surge deployment",
            )

        for forbidden_ignore in ("lab", "lab/*", "lab/index.html"):
            self.assertNotIn(
                forbidden_ignore,
                ignored_entries,
                f".surgeignore must NOT exclude {forbidden_ignore!r}",
            )

        nav_link_re = re.compile(r'<nav\b[^>]*>(.*?)</nav>', re.IGNORECASE | re.DOTALL)
        lab_href_re = re.compile(r'<a\b[^>]*href=["\'](?:/lab/?|/lab/index\.html|lab/?)["\']', re.IGNORECASE)

        for html_name in ROOT_NAV_HTML_FILES:
            html_path = REPO_ROOT / html_name
            self.assertTrue(html_path.is_file(), f"Missing root HTML page: {html_path}")
            content = html_path.read_text(encoding="utf-8")
            nav_match = nav_link_re.search(content)
            self.assertIsNotNone(nav_match, f"Missing <nav> block in {html_name}")
            assert nav_match is not None
            self.assertIsNotNone(
                lab_href_re.search(nav_match.group(1)),
                f"Root <nav> in {html_name} is missing a link to /lab/",
            )

        # Static playground assets exist and respect zero-insect-farming policy
        for rel in ("index.html", "styles.css", "engine.js", "app.js", "data/environments.json", "data/manna_vault_archive.json"):
            asset_path = LAB_DIR / rel
            self.assertTrue(asset_path.is_file(), f"Missing static playground asset: {asset_path}")
            if asset_path.suffix in {".html", ".js", ".json"}:
                assert_zero_insect_farming(asset_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
