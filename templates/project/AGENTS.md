# Project entry

Use the project's requirements, contracts and acceptance examples to determine the change. Follow existing project instructions for local details. Keep current work isolated. In the starter Makefile, `make check` includes `make engineering-check`. For a custom Makefile verify both integrity and quick checks run without duplicating them. Read `engineering/checks.json` for applicable stages and use `make test-integration` where configured. Missing stages remain unverified.

Keep project workflows under `.agents/skills/project-*/`. Avoid duplicating externally supplied skills. For an upgrade use a separate branch and review the preview. Preserve project settings and never patch lock digests.
