# AI Engineering Core

Use a trusted local Git checkout in `$AI_WORKSPACE_ROOT/engineering/core` on Linux with Python 3.10+, Git and Make. Set the root explicitly for other layouts. Only local release tags are read. Fetch trusted tags separately. No service, network access or third-party package is needed for default operations.

## Start a repository

```sh
export AI_WORKSPACE_ROOT="$(cd ../.. && pwd)"  # from engineering/core
cli="$AI_WORKSPACE_ROOT/engineering/core/scripts/engineering.py"
project="$AI_WORKSPACE_ROOT/projects/example"
git init -b main "$project"
python3 "$cli" init --project "$project" --release v1.0.0 --dry-run
python3 "$cli" init --project "$project" --release v1.0.0
python3 "$cli" check --project "$project"
make -C "$project" engineering-check
```

The new project owns its AGENTS.md, Makefile and engineering/checks.json. Existing versions are preserved. Connect the targets yourself when keeping a custom Makefile. Add a real quick check before enabling CI. Until then `make check` reports NOT_READY. See [risk and stages](standards/quality-gates.md). Copy [the CI example](templates/project-ci.yml) into the project's workflows only when ready. Add service checks to match the actual stack. Commit the installed files, including both configuration and lock.

Use `--skill reconcile-engineering-upgrade` only if needed. Default selection is empty. The catalog reserves team-provided names without copying bodies. Keep project workflows in matching `.agents/skills/project-*/SKILL.md` directories with plain name fields. Do not distribute the same skill via personal, workspace and repository scopes. A reservation does not promise the skill is available to any particular agent.

## Pinning and upgrades

The installed engineering.yaml uses the JSON subset of YAML. A separate `--config desired.yaml` can use block YAML when PyYAML is available. Provide all four fields, for example:

```json
{"schema_version":1,"project":"example","release":"v1.0.0","skills":[]}
```

Create an isolated upgrade branch. Use `update --project PATH --release TAG --dry-run` and repeat without the preview flag after reviewing the plan. Pass a separate desired configuration to change selection, including an empty list to remove managed skills. Do not hand-edit the installed pair. Use the same installer checkout for future releases. Regress affected behavior, keep upgrades separate from feature work, and revert the upgrade commit on failure. The CLI rejects unknown tags, changed managed files, path conflicts and moved pins. Caught installation errors roll back file contents. After interruption recover the managed files and lock together from project Git.

The portable checker verifies selection, source paths, owned files and digests offline. Digests cover the UTF-8 destination path, a NUL byte and the exact file bytes. Trust starts at a reviewed Git revision. The CLI additionally compares local tags, Git objects and available cache entries. Cache exports are lazy and disposable. Protect the lock, verification code and workflow through independent review.

## Learning

```sh
python3 "$cli" record --project-id example --input lesson.json
python3 "$cli" retrospective --dry-run
python3 "$cli" retrospective
python3 "$cli" retrospective --complete BATCH_ID --outcomes outcomes.json
```

Use a short sanitized JSON object with problem, root_cause, resolution and arrays of evidence and verification summaries. Missing proof stays pending. Supply a fresh record ID for corrected evidence. Use meaningful events only. Review the local batch every two weeks or at milestones. Outcomes map each proposal ID to an object with outcome (retained, discarded or incorporated) and reference. Inspect the original local evidence before deciding. Never upload the inbox. No command schedules jobs, promotes proposals or publishes code.

Use the narrowest effective change. Keep local and project decisions with their owners. For a general improvement add a regression case, open a maintenance PR and release the tested revision after review. Empty cycles need no branch. [Delivery policy](standards/delivery.md) describes handoff and ownership.
