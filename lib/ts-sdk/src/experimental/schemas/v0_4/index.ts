/**
 * Opportunity and reference schemas for CommonGrants protocol `v0.4.0`.
 *
 * Import from `@common-grants/sdk/experimental/schemas/v0.4`. Dates and times
 * parse into validated ISO 8601 strings rather than `Date` objects.
 *
 * Compared with `v0.5`, `v0.4.0` has no opportunity `identifiers` or `funders`,
 * no `awards` on opportunity details, and an `OppRef` of only `id` and `title`.
 *
 * @experimental Anything under `@common-grants/sdk/experimental/*` may change in
 * any minor release.
 * @packageDocumentation
 */

import { z } from "zod";
import {
  UuidSchema,
  OppStatusSchema,
  OppFundingSchema,
  ApplicantTypeSchema,
  CustomFieldSchema,
  OppTimelineSchema,
  SystemMetadataSchema,
} from "../_shared/index.js";

export * from "../_shared/index.js";

// ############################################################################
// Opportunity reference
// ############################################################################

/**
 * A reference to an opportunity: its `id` and `title`. Sealed, so `identifiers`
 * (added in `v0.5.0`) is rejected.
 *
 * @experimental May change in any minor release.
 */
export const OppRefSchema = z
  .object({
    /** The opportunity's unique identifier. */
    id: UuidSchema,

    /** The title or name of the funding opportunity. */
    title: z.string(),
  })
  .strict();

// ############################################################################
// Base opportunity
// ############################################################################

/**
 * A funding opportunity as defined by protocol `v0.4.0`. Unknown keys,
 * including the `v0.5.0` `identifiers` and `funders`, are stripped.
 *
 * @experimental May change in any minor release.
 */
export const OpportunityBaseSchema = z
  .object({
    /** Globally unique id for the Opportunity */
    id: UuidSchema,

    /** Title or name of the funding Opportunity */
    title: z.string(),

    /** Status of the Opportunity */
    status: OppStatusSchema,

    /** Description of the Opportunity's purpose and scope */
    description: z.string(),

    /** Details about the funding available */
    funding: OppFundingSchema.nullish(),

    /** Key dates for the Opportunity */
    keyDates: OppTimelineSchema.nullish(),

    /** The type of applicant for the opportunity */
    acceptedApplicantTypes: z.array(ApplicantTypeSchema).nullish(),

    /** URL for the original source of the Opportunity */
    source: z.url().nullish(),

    /** Additional custom fields specific to this Opportunity */
    customFields: z.record(z.string(), CustomFieldSchema).nullish(),
  })
  .extend(SystemMetadataSchema.shape);

// ############################################################################
// Opportunity details
// ############################################################################

/**
 * Fields only an opportunity detail response carries in `v0.4.0`.
 *
 * @experimental May change in any minor release.
 */
export const OpportunityDetailFieldsSchema = z.object({
  /**
   * The competitions associated with the opportunity.
   *
   * `CompetitionBase` is not yet modeled in the SDK, so entries are passed
   * through unvalidated rather than dropped.
   */
  competitions: z.array(z.unknown()).optional(),
});

/**
 * A funding opportunity with additional details, as defined by protocol
 * `v0.4.0`. Has no `awards` (added in `v0.5.0`); an `awards` key is stripped.
 *
 * @experimental May change in any minor release.
 */
export const OpportunityDetailsSchema = OpportunityBaseSchema.and(OpportunityDetailFieldsSchema);

// ############################################################################
// Inferred types
// ############################################################################

/** @experimental May change in any minor release. */
export type OppRef = z.infer<typeof OppRefSchema>;
/** @experimental May change in any minor release. */
export type OpportunityBase = z.infer<typeof OpportunityBaseSchema>;
/** @experimental May change in any minor release. */
export type OpportunityDetailFields = z.infer<typeof OpportunityDetailFieldsSchema>;
/** @experimental May change in any minor release. */
export type OpportunityDetails = z.infer<typeof OpportunityDetailsSchema>;
