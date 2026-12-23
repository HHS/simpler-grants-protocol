# CommonGrants CLI

The CommonGrants CLI (`cg`) is a tool for working with the CommonGrants protocol. It simplifies the process of defining, implementing, and validating CommonGrants APIs.

> **Note**: This package is currently in alpha. The commands described below are mocked implementations that will be replaced with full functionality in future releases.

## Installation

```bash
# Install globally
npm install -g @common-grants/cli

# Or use with npx
npx @common-grants/cli <command>
```

## Usage

View available commands and options:

```bash
cg --help
```

Output:

```
CommonGrants CLI tools

Options:
  -V, --version           output the version number
  -h, --help              display help for command

Commands:
  preview <specPath>      Preview an OpenAPI specification
  check                   Validate APIs and specifications
  compile <typespecPath>  Compile a TypeSpec file to OpenAPI
  help [command]          display help for command
```

### Start a New Project

The `cg init` command was removed in v0.7.0. To start a new CommonGrants API, use one of the standalone template repositories:

- [cg-api-template-hono](https://github.com/common-grants/cg-api-template-hono) (Hono / TypeScript)
- [cg-api-template-fastapi](https://github.com/common-grants/cg-api-template-fastapi) (FastAPI / Python)

See the [Getting Started quickstart](https://commongrants.org/getting-started/) for a TypeSpec walkthrough.

### Compile TypeSpec to OpenAPI

Compile a TypeSpec file to an OpenAPI specification:

```bash
cg compile spec.tsp
```

This is a thin wrapper around the `tsp compile` command and uses your project's `tspconfig.yaml` file to determine the output format.

### Preview OpenAPI Specification

Preview an API specification using Swagger UI:

```bash
# Preview a YAML file
cg preview openapi.yaml

# Preview a JSON file
cg preview openapi.json
```

### Validate an API Specification

Validate an API specification against the CommonGrants base protocol. You can optionally specify a specific protocol version to check against, or provide a path to your own base spec. By default, `check spec` uses the latest version of the base protocol bundled with the CLI.

```bash
# Using the base protocol spec bundled with @common-grants/cli, uses the latest version by default
cg check spec openapi.yaml

# Using a specific protocol version
cg check spec openapi.yaml --protocol-version 0.4.0

# Using the path to a locally compiled base spec
cg check spec openapi.yaml --base <path-to-base-spec>
```

Findings are reported as either errors or warnings. Errors fail the command with exit code 1. Warnings are printed, marked `(warning)`, and the command still succeeds with exit code 0, because a route the base spec tags `optional` MAY be omitted by a compliant implementation.

## Development status

This CLI is under active development and only supports the following commands:

- `cg compile`
- `cg preview`
- `cg check spec`

## Anticipated features

The following examples describe the anticipated features of the CLI, but these are not yet implemented and are subject to change.

### Validate API Implementation

Check if an API implementation matches its specification:

```bash
# Basic validation
cg check api https://api.example.com spec.yaml

# Generate validation report
cg check api https://api.example.com spec.yaml --report json

# Validate with authentication
cg check api https://api.example.com spec.yaml --auth bearer:token
```
