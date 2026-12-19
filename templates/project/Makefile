PYTHON ?= python3
ENGINEERING ?= $(AI_WORKSPACE_ROOT)/engineering/core/scripts/engineering.py
RISK ?= R1
.PHONY: engineering-init engineering-update engineering-check check test-integration test-e2e smoke-test release-check
engineering-init:
	$(PYTHON) "$(ENGINEERING)" init --project .
engineering-update:
	$(PYTHON) "$(ENGINEERING)" update --project . --release "$(RELEASE)" $(PREVIEW)
engineering-check:
	$(PYTHON) scripts/common/verify.py
check: engineering-check
	$(PYTHON) scripts/common/checks.py --risk $(RISK)
test-integration: engineering-check
	$(PYTHON) scripts/common/checks.py --stage integration --risk R2
test-e2e: engineering-check
	$(PYTHON) scripts/common/checks.py --stage e2e --risk R2
smoke-test: engineering-check
	$(PYTHON) scripts/common/checks.py --stage smoke --risk R2
release-check: engineering-check
	$(PYTHON) scripts/common/checks.py --stage release --risk R3
