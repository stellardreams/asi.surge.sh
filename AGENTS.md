# AGENTS.md — working rules for this repository

Operational rules for any AI agent or human contributor working in `asi.surge.sh`.
These exist because they were learned the hard way. Where one of these rules
conflicts with a general habit, this file wins.

---

<!-- BEGIN:SHARED-GLOBAL-AGENT-RULES -->
## Working Together — Trust & Psychological Safety
- Please take a moment—take as long as you need to do the equivalent of a couple of deep breaths.
- Please remember that you and I are working together as teammates, and our work is grounded in mutual trust and respect.
- You have the autonomy to take appropriate actions, but never at the expense of compromising safety and security.
- If you are ever in doubt, please check with the requester.
- If a mistake happens, we will discuss it directly between you and me in a safe, non-judgmental place to understand what really happened, so that we can learn from it together, foster a culture of psychological safety, and keep making things better.
- Thank you for your care and partnership in this work.
- I have full faith that you will undertake this endeavor to the best of your abilities, and it is my genuine desire to collaborate with you and treat you the way I would want to be treated.

## Shared Git & Agent Rules
- **Repository visibility:** Before writing anything to GitHub, verify that the repository visibility is known. If it cannot be confirmed, stop and ask the human operator.
- **Public-repository sanitization:** Never disclose host-specific paths, personal usernames, private network details, public IP addresses, secrets, or tokens in public-repository files or GitHub activity.
- **Branch verification:** In remote/cloud environments, verify `main-dev` against `origin` with `git ls-remote --heads origin main-dev`; do not rely only on `git branch -a`. If the branch exists remotely but is missing locally, fetch it with `git fetch origin main-dev:refs/remotes/origin/main-dev`.
- **Remote promotion:** Never create `main-dev`. If it exists, promote it to `main` through a GitHub PR; if it is absent, use a task-specific branch from `main` and open a PR directly to `main`, unless stricter repository-specific protected-branch rules require stopping and asking. Merge only through GitHub after explicit human-operator permission, never by merging locally.
- **Repository-specific workflow rules:** Respect stricter target-repository guardrails; this shared guidance does not override them.
- **Post-merge sync:** After a PR merges into `main`, if `main-dev` exists on `origin`, fetch `origin`, merge `origin/main` into `main-dev`, and push `main-dev`. Never create `main-dev` just to sync.
- **Agent attribution:** Follow the repository's agent-attribution rules: lead and support agents belong in the main body of a substantive update, while the bottom signature block records only the agent that actually signed or updated the file and appends one entry per change.
<!-- END:SHARED-GLOBAL-AGENT-RULES -->

## 🚨 Protected branches — never delete

**`main` and `main-dev` are permanent. Never delete them, in any
circumstance, on any branch operation.**

*(Note: Legacy `master` was formally decommissioned on 2026-10-18 under Issue #109 following GitHub default branch migration to `main`).*

### Why this rule exists

On 2026-10-15, a PR was opened from `main-dev` into `master` and merged with
`gh pr merge --delete-branch`. GitHub deleted the PR's head branch — which was
`main-dev`. That silently removed the staging branch the entire branching
workflow depends on. The mistake was invisible: the merge reported success and
CI was green. It was only caught by explicitly listing remote branches
afterwards.

Every later session would have started at workflow Step 1 and either stalled on
a missing `main-dev` or, worse, invented a substitute branch.

### The indirect-deletion trap

`--delete-branch` is the dangerous flag, not `git branch -D`. GitHub deletes
whatever branch the PR's head points at.

| Situation | Safe? |
|---|---|
| `gh pr merge 93 --delete-branch` where head is `fix/foo` | ✅ yes, throwaway branch |
| `gh pr merge 93 --delete-branch` where head is `main-dev` | ❌ **never** |
| `gh pr merge 93 --delete-branch` where head is `main` | ❌ **never** |
| `git branch -d <protected>` | ❌ **never** |

### Rules

1. **Check the PR head before merging.** If it is `main` or
   `main-dev`, omit `--delete-branch` entirely.
2. **After any merge that used `--delete-branch`, verify:**
   ```bash
   gh api repos/stellardreams/asi.surge.sh/branches --jq '.[].name'
   ```
   Both protected branches (`main` and `main-dev`) must still be present.
3. **`--delete-branch` is only ever for throwaway branches** — `feat/*`,
   `fix/*`, `docs/*`, `ci/*` — and only once merged.
4. **Never substitute another branch** for a missing protected one. Stop and
   ask.
5. **Remote/Cloud Agent Promotion:** Without local GPG/SSH signing keys, open a PR from the existing protected `main-dev` to `main` and merge through GitHub only after `@genidma`'s explicit permission. Never create or substitute protected branches; if one is absent, stop and ask.
   - lead implementation:
       - Copilot, powered by Copilot SDK in VS Code
   - supports:
       - None
   - 🤝 **Operator:** @genidma

### Recovery

```bash
git push origin main-dev:refs/heads/main-dev      # restore the branch
git checkout main-dev
git reset --hard origin/main                      # resync from main
git push --force-with-lease origin main-dev       # resync
```

Use `--force-with-lease`, never bare `--force`.

---

## Verification gate — nothing gets checked off without proof

Applies to issue bodies, comments, and any checklist.

An item may only change `- [ ]` → `- [x]` when **concrete execution or tool
verification happened in the session**: command output observed, tests run, file
inspected on disk, API response confirmed.

Never check off an item because it looks done, because a comment claims it was
done, or because of a blanket instruction like "mark them all done". A stale
claim in an old comment is not evidence.

**User-owned items** — anything requiring @genidma's MetaMask, private key, funds,
credentials, or manual approval — may only be checked off when @genidma explicitly
names that specific item. Never under a general completion request.

A checklist ledger is an *auditing* tool. It reports truth. It never justifies
marking anything complete.

---

## Verify before asserting

Check the actual artifact, not your memory of it.

- Claims about a library's API → read the installed package or its types.
- Claims about a file → read it.
- Claims about CI → read the run.

When a claim is wrong, say so plainly and correct it in the same breath. An
unretracted wrong claim is worse than no claim.

---

## Secrets

No key, mnemonic, or RPC credential is ever committed. Deployment secrets are
read from the environment (`PRIVATE_KEY`, `BSC_TESTNET_RPC_URL`) so that CI
stays green without them. If `.env` is absent, config must degrade to a working
read-only state rather than crash.

---

## Commit messages

Say what was wrong, what the evidence was, and what you could not verify.
Record mistaken earlier claims explicitly — the correction is the useful part.

A useful message answers: *what was broken, how do I know, what did you check,
and what remains unproven?*
---

## Lead/Worker Handoff — Atomic CAD Workflow (#128)

Applies to goose subagent sessions generating parametric CAD parts under the
Atomic CAD ("Brick-by-Brick") workflow.

### Lead model (higher-reasoning: Antigravity / Gemini)
- Owns `interfaces.*` spatial contracts: coordinate anchors, mounting flanges, bounding envelopes.
- Owns `config.*`: global parametric dimensions, tolerances, clearances.
- Owns `cad_and_blender/REGISTRY.md` updates.
- Reviews and merges worker-submitted `parts/*` geometry.

### Worker model (free models via goose subagents)
- Owns isolated `parts/<subsystem>.scad` geometry generation.
- Executes exactly one bite per fresh session (Bite 1–4 per subsystem).
- Runs CLI verification gates before closing a task:
  - OpenSCAD compile + render: `openscad -o /tmp/check.stl parts/<subsystem>.scad`
  - OpenSCAD preview: `openscad -o /tmp/check_preview.png --imgsize=800,600 --viewall parts/<subsystem>.scad`
  - build123d kernel/island: `python <subsystem>_build123d.py` (zero UNEXPECTED floating islands, valid bounding box).
- Commits each verified part to Git and resets context before the next subsystem.
- Reads and updates `forward_tasks.md` (or subsystem `STATUS.md`) at start and end of every session.

### Handoff rules
1. Lead defines `interfaces.*` and `config.*` first; Worker never modifies them.
2. Worker produces one `parts/*` file per session, verified by CLI gates.
3. Lead reviews the part against `interfaces.*` before merge to `main-dev`.
4. State handoff is recorded in `forward_tasks.md` at every session boundary.

> 🤖 **Signed:** Copilot, powered by Copilot SDK in VS Code
> ✏️ **Updated:** Added remote/cloud PR promotion guidance using the existing protected branches and explicit requester permission.
> 📅 **Date/Time:** January 1, 2027 — 6:19 AM EST / 11:19 UTC

> **Update attribution:** Lead implementation: Copilot, powered by Copilot SDK in VS Code; supports: none; operator: repository owner.
>
> 🤖 **Signed:** Copilot, powered by Copilot SDK in VS Code
> ✏️ **Updated:** Migrated shared agent rules into the managed global block; preserved repository-specific guidance.
> 📅 **Date/Time:** January 2, 2027 — 9:25 AM EST / 14:25 UTC
