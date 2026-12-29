RUNTIME_PREFIX := poetry run
.PHONY: install format lint test sdkgen check-sdkgen build check-format check-lint check-types check-fixtures check-award-fixtures check-slot-fixtures check-migration-fixtures check-award-schema check-opportunity-schema check-discovery-schema check-versioned-opportunity-schema checks

install:
	poetry install

format:
	$(RUNTIME_PREFIX) black .

lint:
	$(RUNTIME_PREFIX) ruff check .

test:
	$(RUNTIME_PREFIX) pytest

# Generates the Pydantic schemas from `@common-grants/core/sdkgen` into a temp
# directory and swaps them into common_grants_sdk/schemas/generated/ only after
# compilation succeeds so a failed emit never leaves the tree empty.
SDKGEN_EMIT := cd ../core && ./node_modules/.bin/tsp compile lib/sdkgen.tsp \
	--config ../python-sdk/tspconfig.sdkgen.yaml \
	--emit typespec-sdkgen-pydantic \
	--option typespec-sdkgen-pydantic.emitter-output-dir=

sdkgen:
	@dir=$$(mktemp -d); trap 'rm -rf "$$dir"' EXIT; \
	($(SDKGEN_EMIT)"$$dir") && \
	rm -rf common_grants_sdk/schemas/generated && \
	mkdir common_grants_sdk/schemas/generated && \
	cp -R "$$dir"/. common_grants_sdk/schemas/generated

# Fails if compilation fails or the committed generated schemas differ from a
# fresh emit, without mutating the working tree.
check-sdkgen:
	@dir=$$(mktemp -d); trap 'rm -rf "$$dir"' EXIT; \
	($(SDKGEN_EMIT)"$$dir") || exit 1; \
	if ! diff -ru --exclude=__pycache__ common_grants_sdk/schemas/generated "$$dir"; then \
		echo "common_grants_sdk/schemas/generated is out of date with Core or the emitter."; \
		echo "Run 'make sdkgen' in lib/python-sdk and commit the result."; \
		exit 1; \
	fi; \
	echo "common_grants_sdk/schemas/generated is up to date."

build:
	poetry build

check-format:
	$(RUNTIME_PREFIX) black . --check

check-lint:
	$(RUNTIME_PREFIX) ruff check .

check-types:
	$(RUNTIME_PREFIX) pyright

# Negative type fixtures SHOULD fail pyright — one error per EXPECT-ERROR marker.
# Passes only when the error count matches the marker count exactly, so a guard
# that stops firing (or a new unintended error) both fail the target.
check-fixtures:
	@expected=$$(grep -c 'EXPECT-ERROR' examples/typed_custom_filters_failures.py); \
	actual=$$($(RUNTIME_PREFIX) pyright -p pyrightconfig.fixtures.json --outputjson | $(RUNTIME_PREFIX) python -c 'import json,sys; print(json.load(sys.stdin)["summary"]["errorCount"])'); \
	if [ "$$actual" -eq "$$expected" ]; then \
		echo "negative fixtures OK: $$actual/$$expected expected pyright errors"; \
	else \
		echo "negative fixtures MISMATCH: expected $$expected pyright errors, got $$actual"; \
		exit 1; \
	fi

check-award-fixtures:
	@expected=$$(grep -c 'EXPECT-ERROR' examples/typed_awards_failures.py); \
	actual=$$($(RUNTIME_PREFIX) pyright -p pyrightconfig.awards-fixtures.json --outputjson | $(RUNTIME_PREFIX) python -c 'import json,sys; print(json.load(sys.stdin)["summary"]["errorCount"])'); \
	if [ "$$actual" -eq "$$expected" ]; then \
		echo "award negative fixtures OK: $$actual/$$expected expected pyright errors"; \
	else \
		echo "award negative fixtures MISMATCH: expected $$expected pyright errors, got $$actual"; \
		exit 1; \
	fi

check-slot-fixtures:
	@expected=$$(grep -c 'EXPECT-ERROR' examples/typed_plugin_slots_failures.py); \
	actual=$$($(RUNTIME_PREFIX) pyright -p pyrightconfig.slots-fixtures.json --outputjson | $(RUNTIME_PREFIX) python -c 'import json,sys; print(json.load(sys.stdin)["summary"]["errorCount"])'); \
	if [ "$$actual" -eq "$$expected" ]; then \
		echo "slot negative fixtures OK: $$actual/$$expected expected pyright errors"; \
	else \
		echo "slot negative fixtures MISMATCH: expected $$expected pyright errors, got $$actual"; \
		exit 1; \
	fi

check-migration-fixtures:
	@expected=$$(grep -c 'EXPECT-ERROR' examples/typed_migrations_failures.py); \
	actual=$$($(RUNTIME_PREFIX) pyright -p pyrightconfig.migrations-fixtures.json --outputjson | $(RUNTIME_PREFIX) python -c 'import json,sys; print(json.load(sys.stdin)["summary"]["errorCount"])'); \
	if [ "$$actual" -eq "$$expected" ]; then \
		echo "migration negative fixtures OK: $$actual/$$expected expected pyright errors"; \
	else \
		echo "migration negative fixtures MISMATCH: expected $$expected pyright errors, got $$actual"; \
		exit 1; \
	fi

# Validates JSON the award models serialize against the emitted Core schemas with
# AJV (resolved from lib/ts-sdk's installed dev dependencies). The concrete route
# schemas come from the TS SDK's TypeSpec bundle: `pnpm --filter @common-grants/sdk
# run typespec` generates it, and a missing bundle or dependency fails the check.
SCHEMA_DIR ?= ../../website/public/schemas/yaml
ROUTE_SCHEMAS ?= ../ts-sdk/tsp-output/@typespec/json-schema/schemas.yaml
check-award-schema:
	@dir=$$(mktemp -d); trap 'rm -rf "$$dir"' EXIT; cases="$$dir/award-cases.json"; \
	$(RUNTIME_PREFIX) python -m tests.schemas.award_fixtures "$$cases" && \
	node scripts/check-award-fixtures.mjs --schemas $(SCHEMA_DIR) \
		--route-schemas $(ROUTE_SCHEMAS) --fixtures "$$cases"

# Validates JSON the opportunity models serialize (Core v0.5 identifiers and
# funders) against the emitted model schemas, with the same AJV checker. These are
# model-only cases, so no route bundle is needed.
check-opportunity-schema:
	@dir=$$(mktemp -d); trap 'rm -rf "$$dir"' EXIT; cases="$$dir/opportunity-cases.json"; \
	$(RUNTIME_PREFIX) python -m tests.schemas.opportunity_v05_fixtures "$$cases" && \
	node scripts/check-award-fixtures.mjs --schemas $(SCHEMA_DIR) --fixtures "$$cases"

# Validates JSON the version discovery models serialize against the emitted Core
# v0.6 discovery schemas, with the same AJV checker. Model-only, no route bundle.
check-discovery-schema:
	@dir=$$(mktemp -d); trap 'rm -rf "$$dir"' EXIT; cases="$$dir/discovery-cases.json"; \
	$(RUNTIME_PREFIX) python -m tests.schemas.discovery_fixtures "$$cases" && \
	node scripts/check-award-fixtures.mjs --schemas $(SCHEMA_DIR) --fixtures "$$cases"

# Validates JSON the experimental versioned opportunity models
# (common_grants_sdk.experimental.schemas.v0_4 .. v0_6) serialize against each
# protocol version's published OpenAPI document, with the TS SDK's locked AJV.
OPENAPI_DIR ?= ../../website/public/openapi
check-versioned-opportunity-schema:
	@dir=$$(mktemp -d); trap 'rm -rf "$$dir"' EXIT; cases="$$dir/versioned-opportunity-cases.json"; \
	$(RUNTIME_PREFIX) python -m tests.schemas.versioned_opportunity_fixtures "$$cases" && \
	node scripts/check-versioned-opportunity-fixtures.mjs --openapi-dir $(OPENAPI_DIR) --fixtures "$$cases"

checks: check-format check-lint check-types check-fixtures check-award-fixtures check-slot-fixtures check-migration-fixtures
