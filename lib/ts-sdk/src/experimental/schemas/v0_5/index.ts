/**
 * Opportunity and reference schemas for CommonGrants protocol `v0.5.0`.
 *
 * Import from `@common-grants/sdk/experimental/schemas/v0.5`. Dates and times
 * parse into validated ISO 8601 strings rather than `Date` objects.
 *
 * `v0.5.0` adds opportunity `identifiers` and `funders`, `awards` on opportunity
 * details, and `identifiers` on `OppRef`, along with the identifier and
 * reference models they use.
 *
 * These four fields are optional but not nullable, as in the published
 * `v0.5.0` spec, so an explicit `null` is rejected. The Python SDK reads
 * `null` on them as omitted instead; reconciling the two is tracked in
 * https://github.com/HHS/simpler-grants-protocol/issues/1192.
 *
 * @experimental Anything under `@common-grants/sdk/experimental/*` may change in
 * any minor release.
 * @packageDocumentation
 */

import { z } from "zod";
import {
  IdentifierStatusEnum as StableIdentifierStatusEnum,
  IdentifierSchema as StableIdentifierSchema,
  SystemIdSchema as StableSystemIdSchema,
  IdentifierCollectionSchema as StableIdentifierCollectionSchema,
} from "../../../schemas/zod/identifiers.js";
import {
  OppIdFonSchema as StableOppIdFonSchema,
  OppIdAlnSchema as StableOppIdAlnSchema,
  OppIdsSchema as StableOppIdsSchema,
  OppRefSchema as StableOppRefSchema,
  OrgIdEinSchema as StableOrgIdEinSchema,
  OrgIdUeiSchema as StableOrgIdUeiSchema,
  OrgIdDunsSchema as StableOrgIdDunsSchema,
  OrgIdsSchema as StableOrgIdsSchema,
  OrgRefSchema as StableOrgRefSchema,
  OrgRefCollectionSchema as StableOrgRefCollectionSchema,
} from "../../../schemas/zod/references.js";
import {
  AwdIdFainSchema as StableAwdIdFainSchema,
  AwdIdsSchema as StableAwdIdsSchema,
  AwdRefSchema as StableAwdRefSchema,
} from "../../../schemas/zod/awards.js";
import {
  EmployerTaxIdSchema as StableEmployerTaxIdSchema,
  SamUeiSchema as StableSamUeiSchema,
  DunsSchema as StableDunsSchema,
} from "../../../schemas/zod/types.js";
import { OpportunityBaseSchema as V04OpportunityBaseSchema } from "../v0_4/index.js";

export * from "../_shared/index.js";

// ############################################################################
// Identifier scalars
//
// The identifier and reference schemas below carry no dates, so they are the
// same schema instances as the unversioned SDK exports, rebound here so each
// carries the experimental warning in its documentation.
// ############################################################################

/**
 * Employer Identification Number (EIN), normalized to nine digits.
 *
 * @experimental May change in any minor release.
 */
export const EmployerTaxIdSchema = StableEmployerTaxIdSchema;

/**
 * Unique Entity Identifier (UEI) issued by SAM.gov.
 *
 * @experimental May change in any minor release.
 */
export const SamUeiSchema = StableSamUeiSchema;

/**
 * Data Universal Numbering System (DUNS) number, normalized to nine digits.
 *
 * @experimental May change in any minor release.
 */
export const DunsSchema = StableDunsSchema;

// ############################################################################
// Identifiers
// ############################################################################

/**
 * The lifecycle status of an identifier value.
 *
 * @experimental May change in any minor release.
 */
export const IdentifierStatusEnum = StableIdentifierStatusEnum;

/**
 * A generic identifier issued to a record by a registry.
 *
 * @experimental May change in any minor release.
 */
export const IdentifierSchema = StableIdentifierSchema;

/**
 * The hosting system's own identifier for a record.
 *
 * @experimental May change in any minor release.
 */
export const SystemIdSchema = StableSystemIdSchema;

/**
 * A collection of identifiers associated with a record.
 *
 * @experimental May change in any minor release.
 */
export const IdentifierCollectionSchema = StableIdentifierCollectionSchema;

/**
 * An opportunity's Funding Opportunity Number (FON).
 *
 * @experimental May change in any minor release.
 */
export const OppIdFonSchema = StableOppIdFonSchema;

/**
 * An opportunity's Assistance Listing Number (ALN).
 *
 * @experimental May change in any minor release.
 */
export const OppIdAlnSchema = StableOppIdAlnSchema;

/**
 * Identifiers associated with an opportunity, keyed by registry code.
 *
 * @experimental May change in any minor release.
 */
export const OppIdsSchema = StableOppIdsSchema;

/**
 * An organization's Employer Identification Number (EIN).
 *
 * @experimental May change in any minor release.
 */
export const OrgIdEinSchema = StableOrgIdEinSchema;

/**
 * An organization's Unique Entity Identifier (UEI) from SAM.gov.
 *
 * @experimental May change in any minor release.
 */
export const OrgIdUeiSchema = StableOrgIdUeiSchema;

/**
 * An organization's Data Universal Numbering System (DUNS) number.
 *
 * @experimental May change in any minor release.
 */
export const OrgIdDunsSchema = StableOrgIdDunsSchema;

/**
 * Identifiers associated with an organization, keyed by registry code.
 *
 * @experimental May change in any minor release.
 */
export const OrgIdsSchema = StableOrgIdsSchema;

/**
 * An award's Federal Award Identification Number (FAIN).
 *
 * @experimental May change in any minor release.
 */
export const AwdIdFainSchema = StableAwdIdFainSchema;

/**
 * Identifiers associated with an award.
 *
 * @experimental May change in any minor release.
 */
export const AwdIdsSchema = StableAwdIdsSchema;

// ############################################################################
// References
// ############################################################################

/**
 * A compact reference to an organization.
 *
 * @experimental May change in any minor release.
 */
export const OrgRefSchema = StableOrgRefSchema;

/**
 * A group of organization references with one required primary organization.
 *
 * @experimental May change in any minor release.
 */
export const OrgRefCollectionSchema = StableOrgRefCollectionSchema;

/**
 * A compact reference to an award.
 *
 * @experimental May change in any minor release.
 */
export const AwdRefSchema = StableAwdRefSchema;

/**
 * A reference to an opportunity: its `id`, `title`, and optional
 * `identifiers`. Sealed, so any other key is rejected.
 *
 * @experimental May change in any minor release.
 */
export const OppRefSchema = StableOppRefSchema;

// ############################################################################
// Base opportunity
// ############################################################################

/**
 * A funding opportunity as defined by protocol `v0.5.0`: the `v0.4.0` fields
 * plus optional `identifiers` and `funders`.
 *
 * @experimental May change in any minor release.
 */
export const OpportunityBaseSchema = V04OpportunityBaseSchema.extend({
  /**
   * Organization(s) offering the funding for this Opportunity: one required
   * primary organization plus any others keyed by role.
   */
  funders: OrgRefCollectionSchema.optional(),

  /**
   * System and registry-specific identifiers for the Opportunity, sealed to
   * the base registries (FON, ALN) plus `systemId` and `otherIds`.
   */
  identifiers: OppIdsSchema.optional(),
});

// ############################################################################
// Opportunity details
// ############################################################################

/**
 * Fields only an opportunity detail response carries in `v0.5.0`.
 *
 * @experimental May change in any minor release.
 */
export const OpportunityDetailFieldsSchema = z.object({
  /**
   * Awards that resulted from this opportunity, as references.
   *
   * Omitted means the implementation does not publish this link for the
   * record; an empty array means the link is published and no awards are
   * known.
   */
  awards: z.array(AwdRefSchema).optional(),

  /**
   * The competitions associated with the opportunity.
   *
   * `CompetitionBase` is not yet modeled in the SDK, so entries are passed
   * through unvalidated rather than dropped.
   */
  competitions: z.array(z.unknown()).optional(),
});

/**
 * A funding opportunity with additional details, like related awards, as
 * defined by protocol `v0.5.0`.
 *
 * @experimental May change in any minor release.
 */
export const OpportunityDetailsSchema = OpportunityBaseSchema.and(OpportunityDetailFieldsSchema);

// ############################################################################
// Inferred types
// ############################################################################

/** @experimental May change in any minor release. */
export type EmployerTaxId = z.infer<typeof EmployerTaxIdSchema>;
/** @experimental May change in any minor release. */
export type SamUei = z.infer<typeof SamUeiSchema>;
/** @experimental May change in any minor release. */
export type Duns = z.infer<typeof DunsSchema>;
/** @experimental May change in any minor release. */
export type IdentifierStatus = z.infer<typeof IdentifierStatusEnum>;
/** @experimental May change in any minor release. */
export type Identifier = z.infer<typeof IdentifierSchema>;
/** @experimental May change in any minor release. */
export type SystemId = z.infer<typeof SystemIdSchema>;
/** @experimental May change in any minor release. */
export type IdentifierCollection = z.infer<typeof IdentifierCollectionSchema>;
/** @experimental May change in any minor release. */
export type OppIdFon = z.infer<typeof OppIdFonSchema>;
/** @experimental May change in any minor release. */
export type OppIdAln = z.infer<typeof OppIdAlnSchema>;
/** @experimental May change in any minor release. */
export type OppIds = z.infer<typeof OppIdsSchema>;
/** @experimental May change in any minor release. */
export type OrgIdEin = z.infer<typeof OrgIdEinSchema>;
/** @experimental May change in any minor release. */
export type OrgIdUei = z.infer<typeof OrgIdUeiSchema>;
/** @experimental May change in any minor release. */
export type OrgIdDuns = z.infer<typeof OrgIdDunsSchema>;
/** @experimental May change in any minor release. */
export type OrgIds = z.infer<typeof OrgIdsSchema>;
/** @experimental May change in any minor release. */
export type AwdIdFain = z.infer<typeof AwdIdFainSchema>;
/** @experimental May change in any minor release. */
export type AwdIds = z.infer<typeof AwdIdsSchema>;
/** @experimental May change in any minor release. */
export type OrgRef = z.infer<typeof OrgRefSchema>;
/** @experimental May change in any minor release. */
export type OrgRefCollection = z.infer<typeof OrgRefCollectionSchema>;
/** @experimental May change in any minor release. */
export type AwdRef = z.infer<typeof AwdRefSchema>;
/** @experimental May change in any minor release. */
export type OppRef = z.infer<typeof OppRefSchema>;
/** @experimental May change in any minor release. */
export type OpportunityBase = z.infer<typeof OpportunityBaseSchema>;
/** @experimental May change in any minor release. */
export type OpportunityDetailFields = z.infer<typeof OpportunityDetailFieldsSchema>;
/** @experimental May change in any minor release. */
export type OpportunityDetails = z.infer<typeof OpportunityDetailsSchema>;
