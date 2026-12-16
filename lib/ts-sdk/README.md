# @common-grants/sdk

The CommonGrants protocol TypeScript SDK.

## Table of contents <!-- omit in toc -->

- [Installation](#installation)
- [Usage](#usage)
  - [Quick start](#quick-start)
  - [Kitchen sink example](#kitchen-sink-example)
- [Modules](#modules)
  - [API Client](#api-client)
  - [Schemas and Validation](#schemas-and-validation)
  - [Extensions and Plugins](#extensions-and-plugins)
- [License](#license)

## Installation

```bash
npm install @common-grants/sdk
```

This SDK is published as native ECMAScript modules (ESM) and requires Node.js 22 or later. In
TypeScript and ESM JavaScript projects, use the documented `import` statements without changing
their public package paths.

CommonJS `require()` calls are no longer supported. CommonJS consumers must either migrate their
package to ESM (for example, by setting `"type": "module"` in `package.json`) or load the SDK with
the asynchronous `import()` function.

## Usage

### Quick start

```ts
import { Client, Auth } from "@common-grants/sdk/client";

// 1. Create a client
const client = new Client({
  baseUrl: "https://api.example.org",
  auth: Auth.apiKey("your-api-key"),
});

// 2. Fetch opportunities
const opportunities = await client.opportunities.list();
for (const opp of opportunities.items) {
  console.log(`${opp.title} (${opp.status.value})`);
}
```

### Kitchen sink example

This example shows how the SDK's modules work together: declaring a plugin with typed custom fields and a custom filter, getting a pre-bound client from it, searching with both standard and custom filters, and validating standalone data with schemas.

```ts
import { Auth } from "@common-grants/sdk/client";
import { OpportunityBaseSchema } from "@common-grants/sdk/schemas";
import type { OpportunityBase } from "@common-grants/sdk/types";
import { definePlugin, F } from "@common-grants/sdk/extensions";

// Define a plugin: custom fields attach to schemas, custom filters to routes.
// Keep the `as const` — it is strictly required when the specs are assigned to
// a variable before the call, and harmless inline. Repo convention is to
// always include it.
const myPlugin = definePlugin({
  meta: {
    name: "my-system",
    sourceSystem: "my-system.example.gov",
    capabilities: ["customFields", "customFilters"],
  },
  schemas: {
    Opportunity: {
      customFields: {
        category: { fieldType: "string", description: "Grant category" },
        legacyId: { fieldType: "integer", description: "Legacy system ID" },
      },
    },
  },
  routes: {
    opportunities: {
      search: {
        filters: {
          agency: { filterType: "stringArray", description: "Funding agency code" },
        },
      },
    },
  },
} as const);

// A plugin-bound client parses responses with the plugin's schemas and types
// `search({ filters })` by the filters it registered — no per-call `schema`.
const client = myPlugin.getClient({
  baseUrl: "https://api.example.org",
  auth: Auth.bearer("your-jwt-token"),
});

const results = await client.opportunities.search({
  query: "education",
  filters: {
    status: F.in(["open"]), // standard filter → top-level request field
    agency: F.in(["HHS"]), // registered custom filter → customFilters
  },
});

for (const opp of results.items) {
  console.log(`${opp.title} (${opp.status.value})`);

  // Custom fields are fully typed
  console.log(`  Category: ${opp.customFields?.category?.value}`);
  console.log(`  Legacy ID: ${opp.customFields?.legacyId?.value}`);
}

// Validate standalone JSON data
const rawJson = await fetch("https://api.example.org/data.json").then(r => r.json());
const validated: OpportunityBase = OpportunityBaseSchema.parse(rawJson);
```

## Modules

The SDK is organized into modules, each available as a separate import path. The package has no root export, so import from one of these paths rather than from `@common-grants/sdk` itself:

| Module                                         | Import path                     | Description                                   |
| ---------------------------------------------- | ------------------------------- | --------------------------------------------- |
| [Client](./src/client/README.md)               | `@common-grants/sdk/client`     | HTTP client with auth, pagination, and search |
| [Schemas](./src/schemas/README.md)             | `@common-grants/sdk/schemas`    | Zod schemas for data validation               |
| [Types](./src/schemas/README.md#types)         | `@common-grants/sdk/types`      | Inferred TypeScript types                     |
| [Constants](./src/schemas/README.md#constants) | `@common-grants/sdk/constants`  | Runtime enum constants                        |
| [Extensions](./src/extensions/README.md)       | `@common-grants/sdk/extensions` | Custom field and plugin framework             |

The package also ships experimental modules. Anything under experimental may change in any minor release.

- `@common-grants/sdk/experimental/schemas/v0.3`, `v0.4`, `v0.5`, and `v0.6`: per-version opportunity schemas; see [Experimental versioned opportunity schemas](./src/schemas/README.md#experimental-versioned-opportunity-schemas).
- `@common-grants/sdk/experimental/client`: `VersionedClient`, which reads opportunities at a chosen protocol version; see [Experimental versioned client](./src/client/README.md#experimental-versioned-client).

```ts
import { VersionedClient } from "@common-grants/sdk/experimental/client";

const client = new VersionedClient({ baseUrl: "https://api.example.org", protocolVersion: "0.4" });
const opps = await client.opportunities.list(); // items parsed with the v0.4 schema
const latest = await client.forVersion("0.6").opportunities.list(); // same client, v0.6 schema
```

### API Client

HTTP client with built-in authentication, auto-pagination, protocol version pinning and discovery, and environment variable configuration. See the [Client guide](./src/client/README.md) for setup, authentication, and usage examples. For runnable scripts, see [list-opportunities.ts](./examples/list-opportunities.ts), [get-opportunity.ts](./examples/get-opportunity.ts), and [search-opportunities.ts](./examples/search-opportunities.ts).

### Schemas and Validation

[Zod](https://zod.dev/) schemas for validating and parsing CommonGrants data, along with inferred TypeScript types (`@common-grants/sdk/types`) and runtime enum constants (`@common-grants/sdk/constants`). See the [Schemas guide](./src/schemas/README.md) for validation examples, type safety patterns, and the full API reference.

### Extensions and Plugins

Extension framework for adding typed custom fields to CommonGrants schemas, either ad hoc or as reusable plugins. See the [Extensions guide](./src/extensions/README.md) for the full guide. For runnable scripts, see [custom-fields.ts](./examples/custom-fields.ts) and [plugins.ts](./examples/plugins.ts).

## License

CC0-1.0
