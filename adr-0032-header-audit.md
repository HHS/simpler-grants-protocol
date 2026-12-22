# ADR 0032: header conventions audit

Action item from the Nov 4 milestone planning meeting: for every header in the ADR, cite the standard or precedent it follows, or say why it deviates.

Every claim below was checked against the primary source on 2026-11-05 (RFC text, IANA registries, vendor docs, or a live response). The "Verified" column says how. Nothing is taken from the draft or from search summaries without a check.

## Summary

- Every header follows an RFC or a precedent from a widely used API. No header is a new pattern without a reason.
- The `X-` prefix question is already settled in the draft (RFC 6648). No change needed.
- Two header changes are proposed and applied in the table (marked **Changed** and **Added**):
  1. The default-change `Link` uses the IANA-registered `successor-version` relation (RFC 5829) instead of a custom URI.
  2. A `Link rel="version-history"` to the discovery endpoint joins the lifecycle headers, so a client being retired can find what to move to.
- Everything in "Doc-only edits" is citations and rationale, not header changes.
- On Vary: nothing outside CommonGrants requires it. RFC 9110 makes it a SHOULD on cacheable responses, and OpenStack is a direct precedent for sending it with a version header. The ADR decides the strength.
- In the meeting, Vary was described as handling the "different patch served" case. That's `CG-Version-Served`'s job. Vary only tells caches to key on `CG-Version`. Confirm with Brian.

### Corrections to earlier versions of this audit

- **Vary has an API precedent.** OpenStack always returns `Vary: OpenStack-API-Version`. Earlier versions said no API did this. GitHub and Stripe still omit it.
- **GitHub's `Deprecation` header uses HTTP-date, not RFC 9745's `@<timestamp>` form.** Same header name, different value format. GitHub also returns 410 after sunset, where we return 406.
- **Stripe's lack of a served-version header is "not documented", not "confirmed absent".** The docs page never mentions a response header and a live 401 carried none. A 200 was not tested (needs an API key).

## Header conventions table (paste-ready for the ADR, with the two changes applied)

| Header | Direction | Purpose | Standard / precedent | Deviation and rationale | Status | Verified |
| --- | --- | --- | --- | --- | --- | --- |
| `CG-Version` | Request | Client asks for a full version, e.g. `0.5.0` | Vendor-prefixed request header: `Stripe-Version`, `X-GitHub-Api-Version`, `OpenStack-API-Version`. No `X-` prefix, per RFC 6648 | Name rationale already in the draft (short, pairs with `-Served`, avoids the `Accept-Version` collision) | Unchanged | Stripe docs; GitHub live 400 message names `X-GitHub-API-Version`; OpenStack API-SIG spec; RFC 6648 title and abstract |
| `CG-Version-Served` | Response | Full version actually served, including by default | GitHub: `X-GitHub-Api-Version-Selected`. Shopify: `X-Shopify-API-Version` "reflecting the version used to fulfill the request", which differs from the requested one after fall-forward. OpenStack: echoes `OpenStack-API-Version` with the executed version. Stripe: no response header documented | Suffix is `-Served`, not GitHub's `-Selected`: "Served" also covers fall-forward to the default, where the client selected nothing | Unchanged | GitHub live response; Shopify docs; OpenStack API-SIG spec; Stripe docs (no mention) and live 401 (no header) |
| `Vary: CG-Version` | Response | Tells shared caches to key responses on `CG-Version` | RFC 9110 §12.5.5: an origin server "SHOULD generate a Vary header field on a cacheable response" that depends on a request header. OpenStack always returns `Vary: OpenStack-API-Version` for this reason | GitHub's `Vary` omits its version header; Stripe sends only `Vary: Origin`. CommonGrants chooses to require it because implementers' caching setups are unknown to the protocol and the header costs nothing. Proposed scope: required on cacheable responses, matching the RFC | Unchanged (strength open) | RFC 9110 text; OpenStack API-SIG spec; GitHub and Stripe live responses |
| `Deprecation` | Response | The served version is deprecated | RFC 9745, value is a Structured Field Date: `@1688169599` | GitHub uses the same header name but with an HTTP-date value (pre-RFC format). We follow the published RFC. Note this in the ADR so no one copies GitHub's format | Unchanged | RFC 9745 text (example `Deprecation: @1688169599`); GitHub docs |
| `Sunset` | Response | Date the served version stops responding | RFC 8594, HTTP-date. GitHub uses the same header and format | None. Draft correctly keeps it off default changes: RFC 8594 says Sunset "is not appropriate" for the stage where an API "is not the preferred or recommended version anymore" but "remains operational". After sunset GitHub returns 410; we return 406 `version.retired` (see "Other checks") | Unchanged | RFC 8594 text; GitHub docs |
| `Link` `rel="deprecation"` / `rel="sunset"` | Response | Points to migration docs | RFC 8288. Both relation types are IANA-registered (`deprecation`: RFC 9745 §3; `sunset`: RFC 8594) | None | Unchanged | IANA Link Relations registry |
| `Link` `rel="successor-version"` | Response | Announces a change of default on responses served by default | RFC 5829, IANA-registered: "points to a resource containing the successor version in the version history" | **Changed** from a custom URI relation. RFC 8288 §2.1.2 allows an extension relation that "is a URI", SHOULD be lowercase and "under the control of the person or party defining it", but no tooling recognizes it. Trade-off: the header alone no longer says "the default is moving", only that a successor exists; the date lives in discovery. If that semantic must be machine-readable from the header, revert to the custom URI | **Changed** | RFC 5829 §3.6 text; RFC 8288 §2.1.2 text; IANA registry |
| `Link` `rel="version-history"` | Response | Points to the discovery endpoint `/common-grants/versions` | RFC 5829, IANA-registered: "points to a resource containing the version history". Alternative: `service-desc` (RFC 8631), meant for a machine-readable description such as OpenAPI | **Added.** Sent alongside `Deprecation` and `successor-version` so a client being retired can find what to move to without reading docs. Covers action item 3 (lifecycle) | **Added** | RFC 5829 and RFC 8631 text; IANA registry |
| CORS: `Access-Control-Allow-Headers` / `-Expose-Headers` | Response | Lets browsers send `CG-Version` and read version metadata | Fetch Standard: the CORS-safelisted request headers are only `accept`, `accept-language`, `content-language`, `content-type`, so `CG-Version` needs allow-listing | None | Unchanged | Fetch Standard text |

### Considered, not adopted

| Pattern | Who uses it | Why not | Verified |
| --- | --- | --- | --- |
| `api-supported-versions` / `api-deprecated-versions` response headers | Microsoft Azure services (e.g. Data Manager for Agriculture common response headers) | Discovery endpoint plus the supported list in the 406 body cover the same need without adding two headers to every response | Azure docs page lists both |
| Reusing the request header name on the response | OpenStack (`OpenStack-API-Version` is "always returned in the response") | Already rejected in the draft (request and served values collide in logs) | OpenStack API-SIG spec |
| Custom URI relation for the default change | None (draft's own proposal) | Replaced by `successor-version`, see table | n/a |

## Open decisions

1. **Vary strength.** Options: (a) required on cacheable responses (recommended: matches the RFC's scope and OpenStack's practice, protects implementers who put a CDN in front); (b) SHOULD, mirroring the RFC; (c) drop it, as GitHub and Stripe do. Pick (a) unless implementers push back.
2. **`successor-version` vs custom relation.** Applied as `successor-version` above. Revert if the "default is moving" semantic must live in the header rather than in discovery.

## Doc-only edits (wording, not header changes)

1. Vary spec paragraph: cite RFC 9110 §12.5.5 and OpenStack as precedent; note GitHub and Stripe omit it.
2. Served-version option: one sentence on `-Served` vs GitHub's `-Selected`.
3. 400/406 option: "GitHub returns 400 for an unsupported version and 410 after sunset; we follow RFC 9110 and OpenStack instead."
4. Deprecation: note that GitHub's value format predates RFC 9745 and we use the RFC's `@<timestamp>` form.
5. Options section: one sentence on Microsoft's `api-supported-versions` headers, not adopted.
6. Spec: one line that servers match `CG-Version` case-insensitively (RFC 9110 §5.1: "Field names are case-insensitive"; RFC 9113 §8.2.1: HTTP/2 field names "MUST be converted to lowercase").
7. **Flag for the draft's GitHub comparison:** the draft says GitHub keeps a fixed default until that version closes down. GitHub's docs say unversioned requests "default to the next oldest supported version, not the closing down version". Worth re-reading that paragraph of the draft against the docs.

## Other checks

- **Consistency:** both custom headers use the same `CG-` prefix, hyphens and Title-Case. The values are consistent (full `MAJOR.MINOR.PATCH`, no `v` prefix). Verified against the draft.
- **Name collisions:** IANA HTTP Field Name Registry has no `CG-*`, `Accept-Version` or `API-Version` entries. `Deprecation`, `Sunset`, `Link` and `Vary` are registered as expected. Verified against the registry CSV.
- **Unsupported-version status:** GitHub returns 400 with the supported list in the message (live). The draft uses 406 for unavailable versions, per RFC 9110 §15.5.7 ("according to the proactive negotiation header fields received in the request") and OpenStack, which returns 406 for unsupported versions and 400 for malformed ones. Keep 406, and name GitHub as the precedent we diverge from. Verified: RFC 9110 text, OpenStack spec, GitHub live.

## Verification log (2026-11-05)

| Claim | Source | Method |
| --- | --- | --- |
| `X-` prefix deprecated | RFC 6648 | `curl` rfc-editor.org, title "Deprecating the 'X-' Prefix" |
| `Deprecation: @<unix-timestamp>` | RFC 9745 | `curl` rfc-editor.org, example `Deprecation: @1688169599`, uses RFC 9651 Structured Fields |
| Sunset not for "no longer preferred" | RFC 8594 | `curl` rfc-editor.org, §3 text |
| Vary is SHOULD on cacheable responses | RFC 9110 §12.5.5 | `curl` rfc-editor.org |
| 406 definition | RFC 9110 §15.5.7 | `curl` rfc-editor.org |
| Field names case-insensitive; HTTP/2 lowercases | RFC 9110 §5.1, RFC 9113 §8.2.1 | `curl` rfc-editor.org |
| Extension relations are URIs, lowercase, under definer's control | RFC 8288 §2.1.2 | `curl` rfc-editor.org |
| `successor-version`, `version-history` definitions | RFC 5829 §3.6, §3.4 | `curl` rfc-editor.org |
| `service-desc` definition | RFC 8631 | `curl` rfc-editor.org |
| `deprecation`, `sunset`, `successor-version`, `version-history`, `service-desc` registered | IANA Link Relations | `curl` registry CSV |
| No `CG-*` / `Accept-Version` / `API-Version` field names registered | IANA HTTP Field Names | `curl` registry CSV |
| CORS-safelisted request headers list | Fetch Standard | `curl` fetch.spec.whatwg.org |
| GitHub: `x-github-api-version-selected`, `vary` without version header, 400 on unsupported | api.github.com | live `curl -i` on `/repos/octocat/Hello-World` |
| GitHub: `Deprecation` as HTTP-date, `Sunset` RFC 8594, 410 after sunset, default moves off closing version | docs.github.com/en/rest/about-the-rest-api/api-versions | `curl` page text |
| Stripe: `Stripe-Version` request header; no response header documented | docs.stripe.com/api-versions | `curl` page text (zero mentions of a response header) |
| Stripe: `vary: Origin`, no version header on 401 | api.stripe.com/v1/balance | live `curl -i` (401, no key) |
| Shopify: `X-Shopify-API-Version` reflects version used, differs after fall-forward | shopify.dev/docs/api/usage/versioning | `curl` page text |
| OpenStack: request header, echoed on response, `Vary` always returned, 406/400 split | specs.openstack.org API-SIG microversion spec | `curl` page text |
| Microsoft: `api-supported-versions`, `api-deprecated-versions` | learn.microsoft.com Data Manager for Agriculture common response headers | `curl` page text |

## Sources

- RFCs: [6648](https://www.rfc-editor.org/rfc/rfc6648), [9110](https://www.rfc-editor.org/rfc/rfc9110), [9113](https://www.rfc-editor.org/rfc/rfc9113), [9745](https://www.rfc-editor.org/rfc/rfc9745), [8594](https://www.rfc-editor.org/rfc/rfc8594), [8288](https://www.rfc-editor.org/rfc/rfc8288), [5829](https://www.rfc-editor.org/rfc/rfc5829), [8631](https://www.rfc-editor.org/rfc/rfc8631)
- IANA: [Link Relations](https://www.iana.org/assignments/link-relations/), [HTTP Field Names](https://www.iana.org/assignments/http-fields/)
- [Fetch Standard](https://fetch.spec.whatwg.org/)
- [GitHub REST API versions](https://docs.github.com/en/rest/about-the-rest-api/api-versions)
- [Stripe API versioning](https://docs.stripe.com/api-versions)
- [Shopify API versioning](https://shopify.dev/docs/api/usage/versioning)
- [OpenStack API-SIG microversion specification](https://specs.openstack.org/openstack/api-sig/guidelines/microversion_specification.html)
- [Azure Data Manager for Agriculture common response headers](https://learn.microsoft.com/en-us/rest/api/data-manager-for-agri/common-rest-response-headers)
