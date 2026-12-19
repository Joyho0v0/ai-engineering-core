# Quality gates

Choose checks by the consequence of a failure. Keep independent work moving.

| Transition | Evidence when applicable |
| --- | --- |
| G0 scope | User outcome, business rule, measurable acceptance and material operating constraints |
| G1 design | Ownership, consuming contract and recovery for consequential decisions |
| G2 implementation | Focused static checks, unit tests and build |
| G3 integration | Independent review and observed interaction across affected boundaries |
| G4 release | Isolated staging evidence, migration and rollback plan, explicit production authority |
| G5 operations | Health, alert owner and tested recovery |

Reuse evidence tied to unchanged inputs. G0 and G1 can share one decision. The project owns risk classification, commands and protected CI rules. The squad owns task decisions. CI executes the same commands locally available to contributors. Branch rules and deployment permissions enforce merge and production decisions separately.

## Project checks

Run `python3 scripts/common/checks.py --stage quick --risk R1` from the project root. These are the defaults. Each invocation covers **one stage**. Choose `integration`, `e2e`, `smoke` or `release` separately. Configure only stages that exist. A required stage without applicable checks fails closed. Leave future stages out of required CI until built.

- R0 covers changes without behavior impact. Run relevant basics only.
- R1 adds checks of ordinary changed behavior.
- R2 adds checks of affected contracts, data, permissions or other shared boundaries. Call the relevant integration stage explicitly.
- R3 adds independent review, specialist checks and recovery proof for high-impact operations. Production changes require authorization.

Example project-owned `engineering/checks.json` for a Python repository with real tests:

```json
{
  "schema_version": 1,
  "stages": {
    "quick": [
      {"name": "syntax", "command": ["python3", "-m", "py_compile", "app.py"]},
      {"name": "unit", "min_risk": "R1", "requires": ["tests/test_*.py"],
       "command": ["python3", "-m", "unittest", "discover", "-s", "tests"]}
    ]
  }
}
```

Every applicable entry is required. Omitted `min_risk` means R0. Each `requires` glob must match a local file. Review commands as executable project code. Arguments pass directly to the process. Native `-m unittest` runs must execute at least one case. Other tools or project adapters must return nonzero for empty or wholly skipped required tests. Keep release commands verification-only. Run untrusted changes in isolated CI without deployment credentials.

Exit 0 means PASS for the selected checks. Exit 1 means BLOCK. Exit 2 means NOT_READY or CLI misuse. Release verification exits 3 with APPROVAL after successful checks and never grants authority. Keep advisory WARN findings outside required checks. For a permitted exception record scope, reason, risk, compensation, owner, expiry and follow-up. Authors cannot waive critical correctness, security, data or production controls.

## Independent review handoff

Use one short handoff on the PR. The review service takes base and candidate revisions from GitHub. Use these single-line fields and omit optional fields when unnecessary.

```text
Outcome: A customer can retry a failed save without losing edits.
Acceptance: After a timeout, retry persists one record and keeps the latest text.
Verify: Open the editor, disconnect, save, reconnect and retry. Compare the rendered text with the saved record.
Limits: Offline edits in a second tab are outside this change.
```

Keep the original requirement and a concrete expectation. Link a focused before/after pair for a visual change when useful. Include material constraints and gaps. Keep execution logs, implementation diaries, model transcripts, verdict suggestions and unrelated history out of the handoff. The reviewer derives a failure case independently and inspects the actual delta. Retrieve focused logs only to resolve a specific disputed fact. A new candidate invalidates the old verdict. Reuse a verified independent result on the same inputs.

For repositories using an App-bound gate, require the trusted review check and CI together. Authorize the merge on the reviewed head only. Treat release, administrative changes and production access separately.
