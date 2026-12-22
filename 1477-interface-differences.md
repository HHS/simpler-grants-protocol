@SnowboardTechie here are the differences between the TS and Python `VersionedClient` in #1491. Most of them just follow what each SDK's stable `Client` already does, so the experimental client doesn't introduce a new style on either side.

**Version choice:** you pass the version in, and it defaults to the latest (`0.6.0`). `"0.5"` and `"0.5.x"` both resolve to `0.5.0`. Negotiating with the server through discovery is deferred to a later ticket.

| Area | TypeScript | Python | Why |
| --- | --- | --- | --- |
| Naming | `protocolVersion`, `forVersion` | `protocol_version`, `for_version` | Each language's casing |
| Constructor | One options object (stable `ClientConfig`, with `version` renamed to `protocolVersion`) | `protocol_version`, `config`, `auth` arguments | Matches each stable constructor |
| Unsupported version | Throws `Error` | Raises `ValueError` | Idiomatic error; both list supported versions |
| Typing per version | Inferred from the version string | Overloads: v0.4 models for `"0.4"`, v0.6 models otherwise (including `"0.5"`) | Python can't key types on a string; v0.5 and v0.6 share model classes |
| Calls | Async (promises) | Sync | Each SDK's stable client |
| Options | `signal`, `onParseError` | Neither; bad rows always go to `errors` | The stable Python client has neither |
| Search body | `search` and `filters` only | Also sends the default sort (`lastModifiedAt desc`) | Same body as each stable `search` |
| `forVersion` / `for_version` | New client with the same config and auth | View sharing the parent's `httpx` pool; closing the parent closes it | `fetch` has no pool to share |
| Closing | Not needed | `close()` and context manager | `httpx` needs an explicit close |
| Experimental marker | `@experimental` JSDoc | Warns once on import | Set by the ticket |
| Import boundary | ESLint rule | Test | Each SDK's existing tooling |
| `null` on v0.5 optional fields | Rejected | Treated as omitted | Inherited from #1475 schemas; tracked in #1192 |
| Dates | ISO strings | `date` / `datetime` | Inherited from #1475 schemas |
