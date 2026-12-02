# Development Guide

This document provides instructions for common development tasks in the CommonGrants Python SDK.

## Prerequisites

- Python 3.11 or higher
- Poetry for dependency management

## Development Commands

### Setup

The commands described in this guide should be run from the `python-sdk` directory:
```bash
cd simpler-grants-protocol/lib/python-sdk
```

Install dependencies:
```bash
poetry install
```

### Testing

Run all tests:
```bash
poetry run pytest
```

Run tests with coverage report:
```bash
poetry run pytest --cov=common_grants --cov-report=term-missing
```

### Code Quality

#### Formatting

Format code with Black:
```bash
poetry run black .
```

#### Linting

Check code with Ruff:
```bash
poetry run ruff check .
```

#### Type Checking

Verify types with pyright (basic mode; tests are excluded from the gate; see `pyrightconfig.json`):
```bash
poetry run pyright
```

## Generated schemas (preview)

`common_grants_sdk/schemas/generated/` holds Pydantic models that the
`typespec-sdkgen-pydantic` emitter generates from Core, one package per protocol version
(`v0_3_0` to `v0_6_0`). It's a preview: it isn't in the built package or documented, and
the hand-written models in `common_grants_sdk/schemas/pydantic/` are still what the SDK
uses.

The emitter runs on Node, so these commands need `pnpm install` at the repo root first.

- **Regenerate** with `make sdkgen` after changing Core or the emitter version, and commit
  the result. CI runs `make check-sdkgen` and fails when the committed output is out of
  date.
- **Compare** with `make test-generated`. It runs the test suite with the generated
  v0.5.0 models swapped in for the hand-written ones. Each expected failure is listed,
  with its group and reason, in `tests/generated_expected_failures.json`. The run passes
  when every failure is listed and fails on one that isn't. It also prints listed tests
  that now pass, so the list can be trimmed. It isn't a CI gate.
- **Don't edit** the generated files. Change Core's settings in
  `lib/core/lib/sdkgen.tsp`, or this SDK's in `tspconfig.sdkgen.yaml`.

## Release runbook

Steps to follow when preparing a new release of the CommonGrants Python SDK library.

Feature work that ships with a minor release follows [Hold branches](../README.md#hold-branches) and [Releasing from a hold branch](../README.md#releasing-from-a-hold-branch), including the rules for [SDK changes](../README.md#sdk-changes).

### Pre-release checklist

- [ ] Before merging: 
  - [ ] The package has been installed in a new directory, and all examples listed in the [README](README.md) have been tested
  - [ ] (Optional) A pre-release of the new version with an `alpha`, `beta`, or `rc` tag has been manually published to test the installation from PyPI
  - [ ] An API using this SDK passes the CommonGrants CLI `check spec` command
  - [ ] The PR title uses the [conventional commit type](../README.md#step-2-title-your-pr-with-a-conventional-commit) matching the intended release impact (`fix` = patch, `feat` = minor, `!` = breaking) and meaningfully summarizes the change
- [ ] After merging:
  - [ ] The [Release Please](https://github.com/HHS/simpler-grants-protocol/actions/workflows/cd-release.yml) workflow ran and updated (or opened) the `common-grants-sdk` Release PR

### Release checklist

- [ ] The `common-grants-sdk` Release PR has been merged. This tags the release, creates the [GitHub release](https://github.com/HHS/simpler-grants-protocol/releases), and publishes to PyPI automatically.
- [ ] The auto-generated release notes are accurate
- [ ] The new version appears on [PyPI](https://pypi.org/project/common-grants-sdk/)

### Post-release checklist

- [ ] The Python tab has been reviewed and updated for the following sections of the protocol docs:
  - [ ] [Types](../../website/src/content/docs/protocol/types/)
  - [ ] [Fields](../../website/src/content/docs/protocol/fields/)
  - [ ] [Models](../../website/src/content/docs/protocol/models/)
  - [ ] [Filters](../../website/src/content/docs/protocol/filters/)
  - [ ] [Responses](../../website/src/content/docs/protocol/responses/)
  - [ ] [Pagination](../../website/src/content/docs/protocol/pagination.mdx)
  - [ ] [Sorting](../../website/src/content/docs/protocol/sorting.mdx)
- [ ] The [**FastAPI template**](../../templates/fast-api/DEVELOPMENT.md) has been updated
- [ ] The [Python guide](../../website/src/content/docs/guides/using-python.mdx) has been updated
