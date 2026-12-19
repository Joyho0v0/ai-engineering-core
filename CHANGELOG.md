# 1.1.0

## Added

- Start and stop a private project board from the Core CLI, optionally launching the application after printing the URL. Read a local project file or an existing Multica project.
- Trace dependency chains, missing or cancelled prerequisites, cycles, resource conflicts, milestones and decisions. A host scheduler can publish inspection results and track recovery attempts across restarts.
- Use a short independent review handoff with an observable outcome, acceptance example and optional verification details.

## Fixed

- Core CI discovers the full test suite and rejects missing, empty or wholly skipped required modules.

## Compatibility

- The project configuration and lock remain at schema 1. A v1.1.0 checkout can check and display projects pinned to v1.0.0 when their original tag is available. Upgrades are explicit and preserve project-owned files.
- The board runs from the host checkout. Existing projects can use it without changing their pin. Scheduling, GitHub App credentials and merge automation are separate host configuration. Installing Core neither enables these services nor dispatches agents.

# 1.0.1-rc.2

Discover the full Core suite and require a passing case in each required module. Existing project selections and CI triggers are unchanged.

# 1.0.0

First local installer, offline project checks, private learning inbox and explicit maintenance outcomes. External capabilities are reserved by name. Project check definitions and Makefile remain project-owned.
