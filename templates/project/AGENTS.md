# Project entry

Use the project's requirements, contracts and acceptance examples to determine the change. Follow existing project instructions for local details. Keep current work isolated. Run `make check` for integrity and quick checks. Use `make engineering-check` alone for integrity only. Read `engineering/checks.json` for applicable stages and use `make test-integration` where configured. Missing stages remain unverified.

Keep project workflows under `.agents/skills/project-*/`. Avoid duplicating externally supplied skills. For an upgrade use a separate branch and review the preview. Preserve project settings and never patch lock digests.
