/**
 * Shared building blocks for the experimental versioned opportunity schemas.
 *
 * This module is internal: it is not a public `package.json` subpath. Each
 * versioned entrypoint (`@common-grants/sdk/experimental/schemas/v0.4`, `v0.5`,
 * `v0.6`) re-exports what it needs from here.
 *
 * Unlike the unversioned `@common-grants/sdk/schemas`, which parse dates and
 * times into `Date` objects, these schemas validate ISO 8601 strings and output
 * them unchanged (ADR 0033, "TypeScript date output"), so parsed values stay plain JSON.
 *
 * @experimental Anything under `@common-grants/sdk/experimental/*` may change in
 * any minor release.
 * @packageDocumentation
 */

import { z } from "zod";
import {
  UuidSchema as StableUuidSchema,
  DecimalStringSchema as StableDecimalStringSchema,
} from "../../../schemas/zod/types.js";
import {
  EventTypeEnum as StableEventTypeEnum,
  MoneySchema as StableMoneySchema,
  CustomFieldTypeEnum as StableCustomFieldTypeEnum,
  CustomFieldSchema as StableCustomFieldSchema,
} from "../../../schemas/zod/fields.js";
import {
  OppStatusOptionsEnum as StableOppStatusOptionsEnum,
  OppStatusSchema as StableOppStatusSchema,
  ApplicantTypeOptionsEnum as StableApplicantTypeOptionsEnum,
  ApplicantTypeSchema as StableApplicantTypeSchema,
  OppFundingSchema as StableOppFundingSchema,
} from "../../../schemas/zod/models.js";

// ############################################################################
// Unchanged, date-free sub-schemas
//
// These are the same schema instances as the unversioned SDK exports, rebound
// here so each carries the experimental warning in its documentation.
// ############################################################################

/**
 * A UUID-shaped string.
 *
 * @experimental May change in any minor release.
 */
export const UuidSchema = StableUuidSchema;

/**
 * A decimal number represented as a string.
 *
 * @experimental May change in any minor release.
 */
export const DecimalStringSchema = StableDecimalStringSchema;

/**
 * The kinds of timeline event: `singleDate`, `dateRange`, or `other`.
 *
 * @experimental May change in any minor release.
 */
export const EventTypeEnum = StableEventTypeEnum;

/**
 * An amount of money in a given ISO 4217 currency.
 *
 * @experimental May change in any minor release.
 */
export const MoneySchema = StableMoneySchema;

/**
 * The JSON schema types a custom field value may take.
 *
 * @experimental May change in any minor release.
 */
export const CustomFieldTypeEnum = StableCustomFieldTypeEnum;

/**
 * A custom field attached to a record.
 *
 * @experimental May change in any minor release.
 */
export const CustomFieldSchema = StableCustomFieldSchema;

/**
 * The status values an opportunity may take.
 *
 * @experimental May change in any minor release.
 */
export const OppStatusOptionsEnum = StableOppStatusOptionsEnum;

/**
 * The status of an opportunity.
 *
 * @experimental May change in any minor release.
 */
export const OppStatusSchema = StableOppStatusSchema;

/**
 * The applicant type values an opportunity may accept.
 *
 * @experimental May change in any minor release.
 */
export const ApplicantTypeOptionsEnum = StableApplicantTypeOptionsEnum;

/**
 * A type of applicant an opportunity accepts.
 *
 * @experimental May change in any minor release.
 */
export const ApplicantTypeSchema = StableApplicantTypeSchema;

/**
 * Details about the funding an opportunity makes available.
 *
 * @experimental May change in any minor release.
 */
export const OppFundingSchema = StableOppFundingSchema;

// ############################################################################
// ISO 8601 string scalars
// ############################################################################

/**
 * An ISO 8601 calendar date (`YYYY-MM-DD`). Validates and outputs a `string`.
 *
 * @experimental May change in any minor release.
 */
export const ISODateSchema = z.iso.date();

/**
 * A plain ISO 8601 clock time (`HH:MM:SS` with optional fractional seconds).
 * Validates and outputs a `string`. Rejects UTC offsets such as `17:00:00Z` or
 * `17:00:00+05:00`, matching Core's zone-less `isoTime`.
 *
 * @experimental May change in any minor release.
 */
export const ISOTimeSchema = z.iso.time();

/**
 * An ISO 8601 / RFC 3339 timestamp that must carry a UTC offset (`Z` or
 * `+HH:MM`). Validates and outputs the `string` verbatim without normalizing
 * offsets to `Z`, so callers comparing timestamps should parse them as
 * instants rather than compare raw strings. Offset-less timestamps are
 * rejected, and the `T` and `Z` separators must be uppercase.
 *
 * @experimental May change in any minor release.
 */
export const UTCDateTimeSchema = z.iso.datetime({ offset: true });

// ############################################################################
// System metadata
// ############################################################################

/**
 * Record timestamps, as ISO 8601 strings with a UTC offset (returned verbatim).
 *
 * @experimental May change in any minor release.
 */
export const SystemMetadataSchema = z.object({
  /** The timestamp at which the record was created (ISO 8601 with offset, returned verbatim) */
  createdAt: UTCDateTimeSchema,

  /** The timestamp at which the record was last modified (ISO 8601 with offset, returned verbatim) */
  lastModifiedAt: UTCDateTimeSchema,
});

// ############################################################################
// Event schemas
// ############################################################################

const EventBaseSchema = z.object({
  /** Human-readable name of the event (e.g., 'Application posted', 'Question deadline') */
  name: z.string(),

  /** Type of event */
  eventType: EventTypeEnum,

  /** Description of what this event represents */
  description: z.string().nullish(),
});

/**
 * An event that occurs on a single date, with an optional plain clock time.
 *
 * @experimental May change in any minor release.
 */
export const SingleDateEventSchema = EventBaseSchema.extend({
  /** Type of event */
  eventType: z.literal("singleDate"),

  /** Date of the event in ISO 8601 format: YYYY-MM-DD */
  date: ISODateSchema,

  /** Time of the event in ISO 8601 format: HH:MM:SS */
  time: ISOTimeSchema.nullish(),
});

/**
 * An event that spans a range of dates, with optional plain clock times.
 *
 * @experimental May change in any minor release.
 */
export const DateRangeEventSchema = EventBaseSchema.extend({
  /** Type of event */
  eventType: z.literal("dateRange"),

  /** Start date of the event in ISO 8601 format: YYYY-MM-DD */
  startDate: ISODateSchema,

  /** Start time of the event in ISO 8601 format: HH:MM:SS */
  startTime: ISOTimeSchema.nullish(),

  /** End date of the event in ISO 8601 format: YYYY-MM-DD */
  endDate: ISODateSchema,

  /** End time of the event in ISO 8601 format: HH:MM:SS */
  endTime: ISOTimeSchema.nullish(),
});

/**
 * An event described in free text rather than by specific dates.
 *
 * @experimental May change in any minor release.
 */
export const OtherEventSchema = EventBaseSchema.extend({
  /** Type of event */
  eventType: z.literal("other"),

  /** Details of the event's timeline (e.g. "Every other Tuesday") */
  details: z.string().nullish(),

  /** Description of the event */
  description: z.string().nullish(),
});

/**
 * Any timeline event, discriminated on `eventType`.
 *
 * @experimental May change in any minor release.
 */
export const EventSchema = z.discriminatedUnion("eventType", [
  SingleDateEventSchema,
  DateRangeEventSchema,
  OtherEventSchema,
]);

// ############################################################################
// Timeline schema
// ############################################################################

/**
 * Key dates in an opportunity's timeline.
 *
 * @experimental May change in any minor release.
 */
export const OppTimelineSchema = z
  .object({
    /** The date (and time) at which the opportunity is posted */
    postDate: EventSchema.nullish(),

    /** The date (and time) at which the opportunity closes */
    closeDate: EventSchema.nullish(),

    /** An optional map of other key dates or events in the opportunity timeline */
    otherDates: z.record(z.string(), EventSchema).nullish(),
  })
  .strict();

// ############################################################################
// Inferred types
// ############################################################################

/** @experimental May change in any minor release. */
export type Uuid = z.infer<typeof UuidSchema>;
/** @experimental May change in any minor release. */
export type DecimalString = z.infer<typeof DecimalStringSchema>;
/** @experimental May change in any minor release. */
export type ISODate = z.infer<typeof ISODateSchema>;
/** @experimental May change in any minor release. */
export type ISOTime = z.infer<typeof ISOTimeSchema>;
/** @experimental May change in any minor release. */
export type UTCDateTime = z.infer<typeof UTCDateTimeSchema>;
/** @experimental May change in any minor release. */
export type EventType = z.infer<typeof EventTypeEnum>;
/** @experimental May change in any minor release. */
export type SingleDateEvent = z.infer<typeof SingleDateEventSchema>;
/** @experimental May change in any minor release. */
export type DateRangeEvent = z.infer<typeof DateRangeEventSchema>;
/** @experimental May change in any minor release. */
export type OtherEvent = z.infer<typeof OtherEventSchema>;
/** @experimental May change in any minor release. */
export type Event = z.infer<typeof EventSchema>;
/** @experimental May change in any minor release. */
export type Money = z.infer<typeof MoneySchema>;
/** @experimental May change in any minor release. */
export type CustomFieldType = z.infer<typeof CustomFieldTypeEnum>;
/** @experimental May change in any minor release. */
export type CustomField = z.infer<typeof CustomFieldSchema>;
/** @experimental May change in any minor release. */
export type SystemMetadata = z.infer<typeof SystemMetadataSchema>;
/** @experimental May change in any minor release. */
export type OppStatusOptions = z.infer<typeof OppStatusOptionsEnum>;
/** @experimental May change in any minor release. */
export type OppStatus = z.infer<typeof OppStatusSchema>;
/** @experimental May change in any minor release. */
export type ApplicantTypeOptions = z.infer<typeof ApplicantTypeOptionsEnum>;
/** @experimental May change in any minor release. */
export type ApplicantType = z.infer<typeof ApplicantTypeSchema>;
/** @experimental May change in any minor release. */
export type OppFunding = z.infer<typeof OppFundingSchema>;
/** @experimental May change in any minor release. */
export type OppTimeline = z.infer<typeof OppTimelineSchema>;
