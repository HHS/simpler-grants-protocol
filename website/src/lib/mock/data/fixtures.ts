/**
 * Hand-authored opportunity fixtures for the deterministic mock handlers.
 * Records are stored in their fullest (v0.3+, detail) shape;
 * `shapeOpportunityForVersion` projects them down per version and variant.
 */

import { CANONICAL_RECORD_ID, RESERVED_MISSING_ID } from "./ids";
// Type-only: erased at build time, so this does not close the runtime import
// cycle that `awards.ts` opens by importing this module.
import type { AwdRef, OppRef } from "./awards";
// The award references below are shared with `awards.ts`, which builds each
// award fixture from the same constant, so a title or identifier cannot drift
// between an award and the opportunity that lists it.
import {
  ARTS_CULTURE_AWARD_REF,
  CANONICAL_AWARD_REF,
  CIVIC_TECH_AWARD_REF,
  CLEAN_ENERGY_AMENDMENT_AWARD_REF,
  CLEAN_ENERGY_AWARD_REF,
  COASTAL_RESILIENCE_AWARD_REF,
  DIGITAL_LITERACY_AWARD_REF,
  DOCUMENTED_AWARD_REF,
  HEALTH_OUTREACH_AWARD_REF,
  RURAL_BROADBAND_AWARD_REF,
  WORKFORCE_APPRENTICESHIP_AWARD_REF,
} from "./award-refs";
import type { Identifier, OrgRefCollection } from "./organizations";
import { orgRefCollection, HRSA_ORG_ID, NSF_ORG_ID } from "./organizations";

/**
 * Protocol versions the fixture can shape, matching the specs the docs site
 * publishes. v0.4.0 left the opportunity models untouched, so it shapes
 * identically to v0.3.0. v0.5.0 adds `OppRef.identifiers`, which
 * `shapeOpportunityForVersion` strips for every earlier version, and replaces
 * each nested competition's `opportunityId` with an `opportunity` reference.
 * v0.6.0 adds the version negotiation headers, an optional `searchInfo` on
 * search responses (which the mock doesn't populate yet), and widens the
 * pagination fields to `integer`, so its response bodies still shape
 * identically to v0.5.0.
 */
export const SUPPORTED_VERSIONS = [
  "0.1.0",
  "0.2.0",
  "0.3.0",
  "0.4.0",
  "0.5.0",
  "0.6.0",
] as const;

/** A protocol version the opportunity handlers can shape responses for. */
export type Version = (typeof SUPPORTED_VERSIONS)[number];

/** Narrows an arbitrary version string to a `Version`. */
export function isSupportedVersion(value: string): value is Version {
  return (SUPPORTED_VERSIONS as readonly string[]).includes(value);
}

/**
 * The hosted version sharing `requested`'s major and minor, if any: a request
 * for `0.5.1` is served by `0.5.0`. Expects a well-formed `MAJOR.MINOR.PATCH`.
 */
export function hostedVersionFor(requested: string): Version | undefined {
  const [major, minor] = requested.split(".");
  return SUPPORTED_VERSIONS.find((version) => {
    const [hostedMajor, hostedMinor] = version.split(".");
    return hostedMajor === major && hostedMinor === minor;
  });
}

/** Which endpoint shape to project: the list returns `OpportunityBase`, the
 * single-item read returns `OpportunityDetails` (v0.2+). */
export type ShapeVariant = "list" | "detail";

/** A monetary amount and its ISO 4217 currency (mirrors `Fields.Money`). */
export interface Money {
  amount: string;
  currency: string;
}

/** Opportunity status (mirrors `Models.OppStatus`). */
export interface OppStatus {
  value: "forecasted" | "open" | "closed" | "custom";
  customValue?: string;
  description?: string;
}

/** A single-date event (mirrors the `singleDate` variant of `Fields.Event`). */
export interface SingleDateEvent {
  name: string;
  eventType: "singleDate";
  date: string;
  time?: string;
  description?: string;
}

/** A date-range event (mirrors the `dateRange` variant of `Fields.Event`). */
export interface DateRangeEvent {
  name: string;
  eventType: "dateRange";
  startDate: string;
  startTime?: string;
  endDate: string;
  endTime?: string;
  description?: string;
}

/** A free-form event (mirrors the `other` variant of `Fields.Event`). */
export interface OtherEvent {
  name: string;
  eventType: "other";
  details?: string;
  description?: string;
}

/** Any `Fields.Event` variant. Named to avoid shadowing the DOM `Event`. */
export type TimelineEvent = SingleDateEvent | DateRangeEvent | OtherEvent;

/**
 * Key dates for an opportunity (mirrors `Models.OppTimeline`). `postDate` and
 * `closeDate` are narrowed to `SingleDateEvent` because the close-date filter
 * and sort read `.date`.
 */
export interface OppTimeline {
  postDate?: SingleDateEvent;
  closeDate?: SingleDateEvent;
  otherDates?: Record<string, TimelineEvent>;
}

/** Funding details for an opportunity (mirrors `Models.OppFunding`). */
export interface OppFunding {
  details?: string;
  totalAmountAvailable?: Money;
  minAwardAmount?: Money;
  maxAwardAmount?: Money;
  minAwardCount?: number;
  maxAwardCount?: number;
  estimatedAwardCount?: number;
}

/** An accepted applicant type (mirrors `Models.ApplicantType`, added v0.2). */
export interface ApplicantType {
  value: string;
  customValue?: string;
  description?: string;
}

/** A custom field (mirrors `Fields.CustomField`). */
export interface CustomField {
  name: string;
  fieldType: string;
  value: unknown;
  description?: string;
}

/** Competition status (mirrors `Models.CompetitionStatus`, added v0.2). */
export interface CompetitionStatus {
  value: "open" | "closed" | "custom";
  customValue?: string;
  description?: string;
}

/**
 * Key dates for a competition (mirrors `Models.CompetitionTimeline`, added
 * v0.2). Distinct from `OppTimeline`: competitions use `openDate` (not the
 * opportunity's `postDate`).
 */
export interface CompetitionTimeline {
  openDate?: SingleDateEvent;
  closeDate?: SingleDateEvent;
  otherDates?: Record<string, TimelineEvent>;
}

/**
 * A trimmed competition (mirrors `Models.CompetitionBase`, added v0.2). The
 * full model requires a `forms` object; the mock omits it deliberately.
 * Stored with the v0.2-v0.4 `opportunityId`; see `WireCompetitionPreview`.
 */
export interface Competition {
  id: string;
  opportunityId: string;
  title: string;
  description?: string;
  status: CompetitionStatus;
  keyDates?: CompetitionTimeline;
}

/**
 * A nested competition as a version serves it: v0.5 replaces `opportunityId`
 * with an `opportunity` reference.
 */
export type WireCompetitionPreview = Omit<Competition, "opportunityId"> & {
  opportunityId?: string;
  opportunity?: OppRef;
};

/** A funding opportunity in its fullest (v0.3+, detail) shape. */
/**
 * Identifiers for an opportunity (mirrors `Models.OppIds`). `opp:us:fon` and
 * `opp:us:aln` are base identifiers with their own top-level keys, never filed
 * under `otherIds`, which is only for registries the protocol does not define
 * on the model.
 */
export interface OppIds {
  systemId?: Identifier;
  "opp:us:fon"?: Identifier;
  "opp:us:aln"?: Identifier;
  otherIds?: Record<string, Identifier>;
}

export interface Opportunity {
  id: string;
  title: string;
  identifiers?: OppIds;
  funders?: OrgRefCollection;
  status: OppStatus;
  description: string;
  funding?: OppFunding;
  keyDates?: OppTimeline;
  acceptedApplicantTypes?: ApplicantType[];
  source?: string;
  customFields?: Record<string, CustomField>;
  competitions?: Competition[];
  /**
   * Awards that resulted from this opportunity, as references (added v0.5).
   * Detail-only, like `competitions`: `shapeOpportunityForVersion` strips it
   * from the list variant and from every version below 0.5.0.
   */
  awards?: AwdRef[];
  createdAt: string;
  lastModifiedAt: string;
}

/** Convenience builder for a `Money` amount in USD. */
export function usd(amount: string): Money {
  return { amount, currency: "USD" };
}

/** Convenience builder for a single-date `closeDate` event. */
function closeOn(date: string): SingleDateEvent {
  return {
    name: "Opportunity close date",
    eventType: "singleDate",
    date,
    time: "17:00:00",
    description: "Opportunity closes for all applications",
  };
}

/** Convenience builder for a single-date `postDate` event. */
function postOn(date: string): SingleDateEvent {
  return {
    name: "Opportunity posted date",
    eventType: "singleDate",
    date,
    description: "Opportunity is posted publicly",
  };
}

const legacyId = (value: number): CustomField => ({
  name: "legacyId",
  fieldType: "integer",
  value,
  description: "Legacy system opportunity ID",
});

const programCode = (value: string): CustomField => ({
  name: "programCode",
  fieldType: "string",
  value,
  description: "Funding program code",
});

/**
 * The id the specs publish as the `uuid` example, which Swagger UI pre-fills
 * into the `oppId` box. A fixture record MUST carry this id and mirror the
 * spec's published example values. The value lives in `./ids` as
 * `CANONICAL_RECORD_ID`; this name is the alias the existing suites and the
 * golden matrix address.
 */
export const CANONICAL_OPPORTUNITY_ID = CANONICAL_RECORD_ID;

/**
 * A well-formed UUID reserved for demonstrating the 404 branch — it must never
 * be given to a record.
 */
export const RESERVED_MISSING_OPPORTUNITY_ID = RESERVED_MISSING_ID;

/**
 * The fixture set: 25 opportunities, enough for a real second page at the
 * docs' example page size of 20. The canonical record must carry the newest
 * `lastModifiedAt` so it sorts first under the default ordering.
 */
/** Builds a Federal Opportunity Number entry. */
function fon(value: string): Identifier {
  return {
    registry: {
      code: "opp:us:fon",
      url: "https://commongrants.org/registries/opp-us-fon",
    },
    id: value,
  };
}

/** Builds an Assistance Listing Number entry. */
function aln(value: string): Identifier {
  return {
    registry: {
      code: "opp:us:aln",
      url: "https://commongrants.org/registries/opp-us-aln",
    },
    id: value,
  };
}

/** Builds the hosting system's own identifier for an opportunity. */
function oppSystemId(value: string): Identifier {
  return {
    registry: { code: "opp:grants.gov:system" },
    id: value,
  };
}

export const OPPORTUNITY_FIXTURES: readonly Opportunity[] = Object.freeze([
  // ---- The spec's own documented example (see CANONICAL_OPPORTUNITY_ID) ----
  {
    // Values copied verbatim from the spec's `@example` decorators so the docs
    // and the live response agree. Do not "fix" the 2024 dates — matching the
    // published example is the point.
    id: CANONICAL_OPPORTUNITY_ID,
    title: "Small business grant program",
    identifiers: {
      systemId: oppSystemId(CANONICAL_OPPORTUNITY_ID),
      "opp:us:fon": fon("SBA-2024-SBG-0001"),
      "opp:us:aln": aln("59.037"),
    },
    funders: orgRefCollection(HRSA_ORG_ID),
    status: {
      value: "open",
      description: "The opportunity is currently accepting applications",
    },
    description:
      "This program provides funding to small businesses to help them grow and create jobs",
    funding: {
      totalAmountAvailable: usd("1000000.00"),
      minAwardAmount: usd("10000.00"),
      maxAwardAmount: usd("50000.00"),
      minAwardCount: 5,
      maxAwardCount: 20,
      estimatedAwardCount: 10,
    },
    keyDates: {
      postDate: {
        name: "Opportunity posted date",
        eventType: "singleDate",
        date: "2024-01-15",
        description: "Opportunity is posted publicly",
      },
      closeDate: {
        name: "Opportunity close date",
        eventType: "singleDate",
        date: "2024-12-31",
        time: "17:00:00",
        description: "Opportunity closes for all applications",
      },
      otherDates: {
        anticipatedAward: {
          name: "Anticipated award date",
          eventType: "singleDate",
          date: "2025-03-15",
          description:
            "When we expect to announce awards for this opportunity.",
        },
        applicationPeriod: {
          name: "Application period",
          eventType: "dateRange",
          startDate: "2024-01-01",
          endDate: "2024-01-31",
          endTime: "17:00:00",
          description: "Primary application period for the grant opportunity",
        },
        performancePeriod: {
          name: "Period of Performance",
          eventType: "dateRange",
          startDate: "2024-01-01",
          endDate: "2024-12-31",
          description: "Period of performance for the grant",
        },
        infoSessions: {
          name: "Info sessions",
          eventType: "other",
          details: "Every other Tuesday",
          description: "Info sessions for the opportunity",
        },
      },
    },
    acceptedApplicantTypes: [
      {
        value: "for_profit_small_business",
        description: "For-profit small businesses",
      },
    ],
    source: "https://grants.example.gov/opportunities/small-business",
    customFields: {
      legacyId: legacyId(12344),
      programCode: programCode("SMALL-BIZ"),
    },
    competitions: [
      {
        id: "c0a1b2c3-d4e5-4f60-8a1b-2c3d4e5f6a60",
        opportunityId: CANONICAL_OPPORTUNITY_ID,
        title: "Small business grant program — 2024 Cycle",
        description: "The primary application cycle for the 2024 program year.",
        status: { value: "open", description: "Accepting applications" },
        keyDates: {
          closeDate: closeOn("2024-12-31"),
        },
      },
    ],
    // The canonical award aliases the shared canonical id, exactly as
    // `CANONICAL_AWARD_ID` in `awards.ts` does, so this opportunity's award
    // reference carries the same uuid as the opportunity itself.
    awards: [CANONICAL_AWARD_REF],
    // Chosen so this record sorts first under the list endpoint's default
    // `lastModifiedAt desc` ordering.
    createdAt: "2024-01-15T00:00:00Z",
    lastModifiedAt: "2025-06-01T00:00:00Z",
  },
  // ---- These three share id + title with lib/ts-sdk/examples/mock-api-server.ts on purpose ----
  {
    id: "573525f2-8e15-4405-83fb-e6523511d893",
    title: "STEM Education Grant Program",
    identifiers: {
      "opp:us:fon": fon("ED-GRANTS-2024-STEM-001"),
      "opp:us:aln": aln("84.215"),
      otherIds: {
        // Grants.gov's own numeric opportunity id, distinct from the FON and
        // not a registry the protocol defines as a base identifier.
        "opp:grants.gov:oppId": {
          registry: { code: "opp:grants.gov:oppId" },
          id: "356789",
        },
      },
    },
    status: { value: "open", description: "Currently accepting applications" },
    description:
      "A grant program focused on improving STEM education in under-resourced schools.",
    funding: {
      totalAmountAvailable: usd("2000000.00"),
      minAwardAmount: usd("25000.00"),
      maxAwardAmount: usd("250000.00"),
      minAwardCount: 8,
      maxAwardCount: 40,
      estimatedAwardCount: 20,
    },
    keyDates: {
      postDate: postOn("2025-01-15"),
      closeDate: closeOn("2025-06-30"),
    },
    acceptedApplicantTypes: [
      {
        value: "school_district_independent",
        description: "Independent school districts",
      },
      { value: "higher_education_public", description: "Public universities" },
    ],
    source: "https://grants.example.gov/opportunities/stem-education",
    customFields: {
      legacyId: legacyId(12345),
      programCode: programCode("STEM-ED"),
    },
    competitions: [
      {
        id: "c1a2b3c4-d5e6-4f70-8a1b-2c3d4e5f6a70",
        opportunityId: "573525f2-8e15-4405-83fb-e6523511d893",
        title: "STEM Education Grant — 2025 Cohort",
        description: "The primary application cycle for the 2025 STEM cohort.",
        status: { value: "open", description: "Accepting applications" },
        keyDates: { closeDate: closeOn("2025-06-30") },
      },
    ],
    createdAt: "2025-01-01T00:00:00Z",
    lastModifiedAt: "2025-01-15T00:00:00Z",
  },
  {
    id: "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
    title: "Community Development Grant",
    status: { value: "open", description: "Currently accepting applications" },
    description: "Funding for community development projects in rural areas.",
    funding: {
      totalAmountAvailable: usd("500000.00"),
      minAwardAmount: usd("10000.00"),
      maxAwardAmount: usd("50000.00"),
      minAwardCount: 5,
      maxAwardCount: 20,
      estimatedAwardCount: 10,
    },
    keyDates: {
      postDate: postOn("2025-01-16"),
      closeDate: closeOn("2025-08-15"),
    },
    acceptedApplicantTypes: [
      { value: "non_profit_with_501c3", description: "501(c)(3) non-profits" },
      {
        value: "government_municipal",
        description: "City or township governments",
      },
    ],
    customFields: {
      legacyId: legacyId(12346),
      programCode: programCode("COMM-DEV"),
    },
    createdAt: "2025-01-02T00:00:00Z",
    lastModifiedAt: "2025-01-16T00:00:00Z",
  },
  {
    id: "b2c3d4e5-f6a7-8901-bcde-f12345678901",
    title: "Education Initiative",
    status: {
      value: "forecasted",
      description: "Not yet open for applications",
    },
    description: "Support for education initiatives, opening later this year.",
    funding: {
      totalAmountAvailable: usd("1000000.00"),
      minAwardAmount: usd("20000.00"),
      maxAwardAmount: usd("100000.00"),
      estimatedAwardCount: 15,
    },
    keyDates: {
      postDate: postOn("2025-01-17"),
      closeDate: closeOn("2025-11-01"),
    },
    acceptedApplicantTypes: [
      {
        value: "higher_education_private",
        description: "Private universities",
      },
    ],
    customFields: {
      legacyId: legacyId(12347),
      programCode: programCode("EDU-INIT"),
    },
    createdAt: "2025-01-03T00:00:00Z",
    lastModifiedAt: "2025-01-17T00:00:00Z",
  },
  // ---- Additional records for filter/sort variety ----
  {
    id: "1f0a2b3c-4d5e-4f60-8a1b-2c3d4e5f6a7b",
    title: "Rural Broadband Expansion",
    funders: orgRefCollection(HRSA_ORG_ID),
    status: { value: "forecasted", description: "Anticipated to open in Q3" },
    description:
      "Expanding high-speed broadband access to unserved rural communities.",
    funding: {
      details: "Large infrastructure awards for multi-county deployments.",
      totalAmountAvailable: usd("10000000.00"),
      minAwardAmount: usd("100000.00"),
      maxAwardAmount: usd("2000000.00"),
      minAwardCount: 3,
      maxAwardCount: 12,
      estimatedAwardCount: 6,
    },
    keyDates: {
      postDate: postOn("2025-02-01"),
      closeDate: closeOn("2026-01-31"),
    },
    acceptedApplicantTypes: [
      { value: "government_county", description: "County governments" },
      {
        value: "for_profit_small_business",
        description: "Small telecom providers",
      },
    ],
    awards: [RURAL_BROADBAND_AWARD_REF],
    createdAt: "2025-02-01T00:00:00Z",
    lastModifiedAt: "2025-02-10T00:00:00Z",
  },
  {
    id: "2a3b4c5d-6e7f-4081-9b2c-3d4e5f6a7b8c",
    title: "Small Business Recovery Fund",
    status: { value: "open", description: "Currently accepting applications" },
    description:
      "Grants to help small businesses recover from economic disruption.",
    funding: {
      details: "We'll be awarding between $5,000 and $25,000 per recipient",
      minAwardAmount: usd("5000.00"),
      maxAwardAmount: usd("25000.00"),
      minAwardCount: 20,
      maxAwardCount: 100,
      estimatedAwardCount: 60,
    },
    keyDates: {
      postDate: postOn("2025-02-15"),
      closeDate: closeOn("2025-07-15"),
    },
    acceptedApplicantTypes: [
      {
        value: "for_profit_small_business",
        description: "For-profit small businesses",
      },
    ],
    createdAt: "2025-02-15T00:00:00Z",
    lastModifiedAt: "2025-02-20T00:00:00Z",
  },
  {
    id: "3b4c5d6e-7f80-4192-8c3d-4e5f6a7b8c9d",
    title: "Coastal Resilience Grant",
    funders: orgRefCollection(NSF_ORG_ID),
    status: {
      value: "closed",
      description: "No longer accepting applications",
    },
    description:
      "Funding for coastal communities to build resilience against flooding.",
    funding: {
      totalAmountAvailable: usd("250000.00"),
      minAwardAmount: usd("15000.00"),
      maxAwardAmount: usd("75000.00"),
      estimatedAwardCount: 5,
    },
    keyDates: {
      postDate: postOn("2024-06-01"),
      closeDate: closeOn("2024-12-31"),
    },
    acceptedApplicantTypes: [
      { value: "government_municipal", description: "Coastal municipalities" },
    ],
    awards: [COASTAL_RESILIENCE_AWARD_REF],
    createdAt: "2024-06-01T00:00:00Z",
    lastModifiedAt: "2025-01-05T00:00:00Z",
  },
  {
    id: "4c5d6e7f-8091-42a3-9d4e-5f6a7b8c9d0e",
    title: "Clean Energy Innovation",
    funders: orgRefCollection(NSF_ORG_ID),
    status: { value: "open", description: "Currently accepting applications" },
    description:
      "Supporting research and deployment of clean energy technologies.",
    funding: {
      totalAmountAvailable: usd("5000000.00"),
      minAwardAmount: usd("50000.00"),
      maxAwardAmount: usd("500000.00"),
      minAwardCount: 5,
      maxAwardCount: 25,
      estimatedAwardCount: 12,
    },
    keyDates: {
      postDate: postOn("2025-03-01"),
      closeDate: closeOn("2025-09-30"),
    },
    acceptedApplicantTypes: [
      {
        value: "higher_education_public",
        description: "Public research universities",
      },
      {
        value: "for_profit_not_small_business",
        description: "Energy companies",
      },
    ],
    competitions: [
      {
        id: "c2b3c4d5-e6f7-4081-9b2c-3d4e5f6a7b81",
        opportunityId: "4c5d6e7f-8091-42a3-9d4e-5f6a7b8c9d0e",
        title: "Clean Energy Innovation — Research Track",
        description: "Applications for early-stage research projects.",
        status: { value: "open", description: "Accepting applications" },
        keyDates: { closeDate: closeOn("2025-09-30") },
      },
    ],
    // The base award and its amendment: the one opportunity carrying two.
    awards: [CLEAN_ENERGY_AWARD_REF, CLEAN_ENERGY_AMENDMENT_AWARD_REF],
    createdAt: "2025-03-01T00:00:00Z",
    lastModifiedAt: "2025-03-12T00:00:00Z",
  },
  {
    id: "5d6e7f80-91a2-43b4-8e5f-6a7b8c9d0e1f",
    title: "Workforce Apprenticeship Program",
    funders: orgRefCollection(HRSA_ORG_ID, { passThrough: NSF_ORG_ID }),
    status: {
      value: "closed",
      description: "No longer accepting applications",
    },
    description:
      "Establishing registered apprenticeships in high-demand trades.",
    funding: {
      totalAmountAvailable: usd("1200000.00"),
      minAwardAmount: usd("30000.00"),
      maxAwardAmount: usd("120000.00"),
      estimatedAwardCount: 10,
    },
    keyDates: {
      postDate: postOn("2024-09-01"),
      closeDate: closeOn("2025-02-28"),
    },
    acceptedApplicantTypes: [
      {
        value: "organization",
        description: "Workforce development organizations",
      },
    ],
    awards: [WORKFORCE_APPRENTICESHIP_AWARD_REF],
    createdAt: "2024-09-01T00:00:00Z",
    lastModifiedAt: "2025-02-28T00:00:00Z",
  },
  {
    id: "6e7f8091-a2b3-44c5-9f60-7b8c9d0e1f20",
    title: "Community Health Outreach",
    funders: orgRefCollection(HRSA_ORG_ID),
    status: {
      value: "custom",
      customValue: "under_review",
      description: "Applications received are under review by the committee",
    },
    description:
      "Expanding preventive health services in underserved neighborhoods.",
    funding: {
      totalAmountAvailable: usd("750000.00"),
      minAwardAmount: usd("10000.00"),
      maxAwardAmount: usd("60000.00"),
      estimatedAwardCount: 15,
    },
    keyDates: {
      postDate: postOn("2025-01-10"),
      closeDate: closeOn("2025-05-15"),
    },
    acceptedApplicantTypes: [
      {
        value: "non_profit_with_501c3",
        description: "Community health non-profits",
      },
    ],
    awards: [HEALTH_OUTREACH_AWARD_REF],
    createdAt: "2025-01-10T00:00:00Z",
    lastModifiedAt: "2025-05-16T00:00:00Z",
  },
  {
    id: "7f8091a2-b3c4-45d6-8071-8c9d0e1f2031",
    title: "Arts & Culture Preservation",
    funders: orgRefCollection(NSF_ORG_ID),
    status: {
      value: "custom",
      customValue: "archived",
      description:
        "The opportunity is archived and shouldn't appear in search results",
    },
    description:
      "Preserving local arts, cultural heritage, and historic landmarks.",
    funding: {
      totalAmountAvailable: usd("300000.00"),
      minAwardAmount: usd("5000.00"),
      maxAwardAmount: usd("30000.00"),
      estimatedAwardCount: 20,
    },
    keyDates: {
      postDate: postOn("2024-04-01"),
      closeDate: closeOn("2024-10-31"),
    },
    acceptedApplicantTypes: [
      { value: "non_profit_with_501c3", description: "Arts non-profits" },
      { value: "individual", description: "Individual artists" },
    ],
    awards: [ARTS_CULTURE_AWARD_REF],
    createdAt: "2024-04-01T00:00:00Z",
    lastModifiedAt: "2024-11-01T00:00:00Z",
  },
  // ---- Growth records (#1101). Keep every `lastModifiedAt` before the
  // canonical record's, and keep all amounts USD (a test pins that a
  // EUR-denominated bound matches zero records). ----
  {
    id: "8091a2b3-c4d5-46e7-8293-9d0e1f203142",
    title: "Urban Tree Canopy Grant",
    status: { value: "open", description: "Currently accepting applications" },
    description:
      "Planting and maintaining urban tree canopy in heat-vulnerable neighborhoods.",
    funding: {
      totalAmountAvailable: usd("900000.00"),
      minAwardAmount: usd("25000.00"),
      maxAwardAmount: usd("150000.00"),
      minAwardCount: 4,
      maxAwardCount: 15,
      estimatedAwardCount: 8,
    },
    keyDates: {
      postDate: postOn("2025-03-15"),
      closeDate: closeOn("2025-10-15"),
    },
    acceptedApplicantTypes: [
      { value: "government_municipal", description: "City governments" },
      {
        value: "non_profit_with_501c3",
        description: "Urban forestry non-profits",
      },
    ],
    customFields: {
      legacyId: legacyId(12348),
      programCode: programCode("URBAN-TREE"),
    },
    createdAt: "2025-03-15T00:00:00Z",
    lastModifiedAt: "2025-03-20T00:00:00Z",
  },
  {
    id: "91a2b3c4-d5e6-47f8-93a4-0e1f20314253",
    title: "Rural Health Clinic Modernization",
    identifiers: {
      "opp:us:aln": aln("93.224"),
    },
    funders: orgRefCollection(HRSA_ORG_ID),
    status: { value: "open", description: "Currently accepting applications" },
    description:
      "Modernizing facilities and equipment at rural health clinics.",
    funding: {
      totalAmountAvailable: usd("3200000.00"),
      minAwardAmount: usd("100000.00"),
      maxAwardAmount: usd("400000.00"),
      estimatedAwardCount: 8,
    },
    keyDates: {
      postDate: postOn("2025-04-01"),
      closeDate: closeOn("2025-12-01"),
    },
    acceptedApplicantTypes: [
      {
        value: "non_profit_with_501c3",
        description: "Non-profit clinic operators",
      },
      { value: "government_county", description: "County health departments" },
    ],
    competitions: [
      {
        id: "c3c4d5e6-f708-4192-8c3d-4e5f6a7b8c92",
        opportunityId: "91a2b3c4-d5e6-47f8-93a4-0e1f20314253",
        title: "Rural Health Clinic Modernization — FY25 Round",
        description: "The fiscal-year 2025 application round.",
        status: { value: "open", description: "Accepting applications" },
        keyDates: { closeDate: closeOn("2025-12-01") },
      },
    ],
    awards: [DOCUMENTED_AWARD_REF],
    createdAt: "2025-04-01T00:00:00Z",
    lastModifiedAt: "2025-04-10T00:00:00Z",
  },
  {
    id: "a2b3c4d5-e6f7-4809-84b5-1f2031425364",
    title: "Watershed Restoration Partnership",
    status: { value: "open", description: "Currently accepting applications" },
    description:
      "Restoring degraded watersheds through multi-stakeholder partnerships.",
    funding: {
      totalAmountAvailable: usd("1800000.00"),
      minAwardAmount: usd("50000.00"),
      maxAwardAmount: usd("300000.00"),
      minAwardCount: 4,
      maxAwardCount: 12,
      estimatedAwardCount: 6,
    },
    keyDates: {
      postDate: postOn("2025-05-01"),
      closeDate: closeOn("2026-03-31"),
    },
    acceptedApplicantTypes: [
      {
        value: "government_state",
        description: "State environmental agencies",
      },
      {
        value: "non_profit_with_501c3",
        description: "Watershed conservation non-profits",
      },
    ],
    createdAt: "2025-05-01T00:00:00Z",
    lastModifiedAt: "2025-05-08T00:00:00Z",
  },
  {
    id: "b3c4d5e6-f708-491a-95c6-203142536475",
    title: "Digital Literacy for Seniors",
    funders: orgRefCollection(NSF_ORG_ID),
    status: { value: "open", description: "Currently accepting applications" },
    description:
      "Teaching digital skills to older adults through community programs.",
    funding: {
      totalAmountAvailable: usd("320000.00"),
      minAwardAmount: usd("8000.00"),
      maxAwardAmount: usd("40000.00"),
      estimatedAwardCount: 12,
    },
    keyDates: {
      postDate: postOn("2025-02-20"),
      closeDate: closeOn("2025-08-31"),
    },
    acceptedApplicantTypes: [
      {
        value: "non_profit_with_501c3",
        description: "Senior services non-profits",
      },
      { value: "organization", description: "Community organizations" },
    ],
    customFields: {
      legacyId: legacyId(12349),
      programCode: programCode("DIG-LIT"),
    },
    awards: [DIGITAL_LITERACY_AWARD_REF],
    createdAt: "2025-02-20T00:00:00Z",
    lastModifiedAt: "2025-02-25T00:00:00Z",
  },
  {
    id: "c4d5e6f7-0819-42ab-86d7-314253647586",
    title: "First-Time Farmer Support",
    status: {
      value: "forecasted",
      description: "Anticipated to open in early 2026",
    },
    description:
      "Startup support for first-time farmers and beginning ranchers.",
    funding: {
      totalAmountAvailable: usd("640000.00"),
      minAwardAmount: usd("20000.00"),
      maxAwardAmount: usd("80000.00"),
      estimatedAwardCount: 10,
    },
    keyDates: {
      postDate: postOn("2026-01-15"),
      closeDate: closeOn("2026-04-30"),
    },
    acceptedApplicantTypes: [
      { value: "individual", description: "Individual farmers" },
      {
        value: "for_profit_small_business",
        description: "Small family farm businesses",
      },
    ],
    createdAt: "2025-04-20T00:00:00Z",
    lastModifiedAt: "2025-04-22T00:00:00Z",
  },
  {
    id: "d5e6f708-192a-43bc-97e8-425364758697",
    title: "Regional Transit Electrification",
    status: {
      value: "forecasted",
      description: "Anticipated to open in Q4",
    },
    description:
      "Converting regional bus fleets to zero-emission vehicles with charging infrastructure.",
    funding: {
      details:
        "Large capital awards for zero-emission bus fleets and charging infrastructure.",
      totalAmountAvailable: usd("12000000.00"),
      minAwardAmount: usd("500000.00"),
      maxAwardAmount: usd("1500000.00"),
      minAwardCount: 4,
      maxAwardCount: 10,
      estimatedAwardCount: 6,
    },
    keyDates: {
      postDate: postOn("2025-11-01"),
      closeDate: closeOn("2026-06-30"),
    },
    acceptedApplicantTypes: [
      {
        value: "government_special_district",
        description: "Transit authorities",
      },
      { value: "government_municipal", description: "City governments" },
    ],
    createdAt: "2025-03-05T00:00:00Z",
    lastModifiedAt: "2025-03-30T00:00:00Z",
  },
  {
    id: "e6f70819-2a3b-44cd-88f9-536475869708",
    title: "Tribal Cultural Preservation",
    status: {
      value: "forecasted",
      description: "Anticipated to open in the fall",
    },
    description: "Preserving tribal languages, traditions, and cultural sites.",
    funding: {
      totalAmountAvailable: usd("450000.00"),
      minAwardAmount: usd("15000.00"),
      maxAwardAmount: usd("90000.00"),
      estimatedAwardCount: 6,
    },
    keyDates: {
      postDate: postOn("2025-09-01"),
      closeDate: closeOn("2026-02-28"),
    },
    acceptedApplicantTypes: [
      { value: "government_tribal", description: "Tribal governments" },
      {
        value: "organization_tribal_other",
        description: "Tribal cultural organizations",
      },
    ],
    createdAt: "2025-01-25T00:00:00Z",
    lastModifiedAt: "2025-02-03T00:00:00Z",
  },
  {
    id: "f708192a-3b4c-45de-990a-647586970819",
    title: "Disaster Preparedness Micro-grants",
    status: {
      value: "closed",
      description: "No longer accepting applications",
    },
    description:
      "Micro-grants for neighborhood-level disaster preparedness projects.",
    funding: {
      details:
        "Micro-grants disbursed on a rolling basis until funds were exhausted.",
      totalAmountAvailable: usd("150000.00"),
      minAwardAmount: usd("2500.00"),
      maxAwardAmount: usd("7500.00"),
      maxAwardCount: 60,
      estimatedAwardCount: 45,
    },
    keyDates: {
      postDate: postOn("2024-05-01"),
      closeDate: closeOn("2024-08-15"),
    },
    acceptedApplicantTypes: [
      {
        value: "non_profit_with_501c3",
        description: "Community preparedness non-profits",
      },
      { value: "organization", description: "Neighborhood associations" },
    ],
    createdAt: "2024-05-01T00:00:00Z",
    lastModifiedAt: "2024-08-20T00:00:00Z",
  },
  {
    id: "08192a3b-4c5d-46ef-8a1b-758697081920",
    title: "Veteran Entrepreneurship Initiative",
    status: {
      value: "closed",
      description: "No longer accepting applications",
    },
    description:
      "Business startup grants and mentorship for veteran entrepreneurs.",
    funding: {
      totalAmountAvailable: usd("480000.00"),
      minAwardAmount: usd("12000.00"),
      maxAwardAmount: usd("60000.00"),
      estimatedAwardCount: 10,
    },
    keyDates: {
      postDate: postOn("2024-10-01"),
      closeDate: closeOn("2025-01-31"),
    },
    acceptedApplicantTypes: [
      { value: "individual", description: "Individual veterans" },
      {
        value: "for_profit_small_business",
        description: "Veteran-owned small businesses",
      },
    ],
    customFields: {
      legacyId: legacyId(12350),
      programCode: programCode("VET-BIZ"),
    },
    // Demonstrates the documented empty-array case: the link is published and
    // no awards are known yet, which is distinct from `awards` being absent
    // (the implementation does not publish the link for the record). No award
    // fixture references this opportunity, so the empty array is truthful.
    awards: [],
    createdAt: "2024-10-01T00:00:00Z",
    lastModifiedAt: "2025-02-01T00:00:00Z",
  },
  {
    id: "192a3b4c-5d6e-4701-8b2c-869708192a3b",
    title: "School Nutrition Improvement",
    status: {
      value: "closed",
      description: "No longer accepting applications",
    },
    description:
      "Upgrading school kitchens and sourcing fresh local ingredients.",
    funding: {
      totalAmountAvailable: usd("720000.00"),
      minAwardAmount: usd("18000.00"),
      maxAwardAmount: usd("90000.00"),
      estimatedAwardCount: 8,
    },
    keyDates: {
      postDate: postOn("2024-07-15"),
      closeDate: closeOn("2024-11-30"),
    },
    acceptedApplicantTypes: [
      {
        value: "school_district_independent",
        description: "Independent school districts",
      },
      { value: "government_municipal", description: "Municipal school boards" },
    ],
    createdAt: "2024-07-15T00:00:00Z",
    lastModifiedAt: "2024-12-05T00:00:00Z",
  },
  {
    id: "2a3b4c5d-6e7f-4812-9c3d-970819202a3b",
    title: "Affordable Housing Predevelopment",
    status: {
      value: "closed",
      description: "No longer accepting applications",
    },
    description:
      "Predevelopment financing for affordable housing projects seeking site control.",
    funding: {
      totalAmountAvailable: usd("2500000.00"),
      minAwardAmount: usd("100000.00"),
      maxAwardAmount: usd("500000.00"),
      minAwardCount: 3,
      maxAwardCount: 8,
      estimatedAwardCount: 5,
    },
    keyDates: {
      postDate: postOn("2024-08-01"),
      closeDate: closeOn("2025-03-15"),
    },
    acceptedApplicantTypes: [
      {
        value: "non_profit_with_501c3",
        description: "Non-profit housing developers",
      },
      {
        value: "government_municipal",
        description: "Municipal housing authorities",
      },
    ],
    competitions: [
      {
        id: "c4d5e6f7-0819-42ab-9d4e-5f6a7b8ca3b4",
        opportunityId: "2a3b4c5d-6e7f-4812-9c3d-970819202a3b",
        title: "Affordable Housing Predevelopment — Round 2",
        description: "The second and final application round.",
        status: { value: "closed", description: "Round closed" },
        keyDates: { closeDate: closeOn("2025-03-15") },
      },
    ],
    createdAt: "2024-08-01T00:00:00Z",
    lastModifiedAt: "2025-03-21T00:00:00Z",
  },
  {
    id: "3b4c5d6e-7f80-4923-8d4e-08192a3b4c5d",
    title: "Civic Tech Fellows",
    funders: orgRefCollection(NSF_ORG_ID),
    status: {
      value: "custom",
      customValue: "paused",
      description: "The program is paused pending a funding review",
    },
    description:
      "Fellowships placing technologists in local government for a year of service.",
    funding: {
      totalAmountAvailable: usd("600000.00"),
      minAwardAmount: usd("50000.00"),
      maxAwardAmount: usd("100000.00"),
      estimatedAwardCount: 6,
    },
    keyDates: {
      postDate: postOn("2025-01-20"),
      closeDate: closeOn("2025-04-30"),
    },
    acceptedApplicantTypes: [
      { value: "individual", description: "Individual technologists" },
      {
        value: "higher_education_public",
        description: "Public university partners",
      },
    ],
    awards: [CIVIC_TECH_AWARD_REF],
    createdAt: "2025-01-20T00:00:00Z",
    lastModifiedAt: "2025-05-02T00:00:00Z",
  },
  {
    id: "4c5d6e7f-8091-4a34-9e5f-192a3b4c5d6e",
    title: "Main Street Revitalization",
    status: {
      value: "custom",
      customValue: "awarded",
      description:
        "Awards have been announced and agreements are being executed",
    },
    description:
      "Restoring historic commercial corridors and supporting storefront businesses.",
    funding: {
      totalAmountAvailable: usd("1100000.00"),
      minAwardAmount: usd("30000.00"),
      maxAwardAmount: usd("110000.00"),
      estimatedAwardCount: 10,
    },
    keyDates: {
      postDate: postOn("2024-03-01"),
      closeDate: closeOn("2024-09-30"),
    },
    acceptedApplicantTypes: [
      { value: "government_municipal", description: "City governments" },
      {
        value: "non_profit_with_501c3",
        description: "Main street organizations",
      },
    ],
    customFields: {
      legacyId: legacyId(12351),
      programCode: programCode("MAIN-ST"),
    },
    createdAt: "2024-03-01T00:00:00Z",
    lastModifiedAt: "2024-12-15T00:00:00Z",
  },
  {
    id: "5d6e7f80-91a2-4b45-8f60-2a3b4c5d6e7f",
    title: "Ocean Plastics Research Challenge",
    status: {
      value: "custom",
      customValue: "under_review",
      description:
        "Submissions are under peer review; results expected next quarter",
    },
    description:
      "Research into scalable methods for removing plastics from marine environments.",
    funding: {
      totalAmountAvailable: usd("950000.00"),
      minAwardAmount: usd("75000.00"),
      maxAwardAmount: usd("190000.00"),
      estimatedAwardCount: 5,
    },
    keyDates: {
      postDate: postOn("2024-12-01"),
      closeDate: closeOn("2025-05-31"),
    },
    acceptedApplicantTypes: [
      {
        value: "higher_education_public",
        description: "Public research universities",
      },
      {
        value: "higher_education_private",
        description: "Private research universities",
      },
    ],
    createdAt: "2024-12-01T00:00:00Z",
    lastModifiedAt: "2025-05-30T00:00:00Z",
  },
]);

/** An opportunity as a version serves it (see `WireCompetitionPreview`). */
export type WireOpportunity = Omit<Opportunity, "competitions"> & {
  competitions?: WireCompetitionPreview[];
};

/**
 * Projects a record down to the shape a given version + variant should emit.
 * Returns a shallow copy; the original is untouched.
 */
export function shapeOpportunityForVersion(
  opp: Opportunity,
  version: Version,
  variant: ShapeVariant = "list",
): WireOpportunity {
  const shaped: WireOpportunity = { ...opp };

  // `competitions` and `awards` only exist on the detail
  // (OpportunityDetails) shape.
  if (variant === "list") {
    delete shaped.competitions;
    delete shaped.awards;
  }

  // v0.1 predates both `acceptedApplicantTypes` and `OpportunityDetails`.
  if (version === "0.1.0") {
    delete shaped.acceptedApplicantTypes;
    delete shaped.competitions;
  }

  // `OppRef.identifiers`, `OpportunityBase.funders`, and
  // `OpportunityDetails.awards` are all `@added(v0_5)`.
  // Ordering is compared inline rather than via `isAtLeastVersion`, because
  // `availability.ts` imports this module and the reverse import would be a
  // runtime cycle. `awards.ts` has no such constraint and uses the helper.
  if (
    SUPPORTED_VERSIONS.indexOf(version) < SUPPORTED_VERSIONS.indexOf("0.5.0")
  ) {
    delete shaped.identifiers;
    delete shaped.funders;
    delete shaped.awards;
  }

  // `CompetitionBase.opportunity` replaces `opportunityId` at v0.5.
  if (
    shaped.competitions &&
    SUPPORTED_VERSIONS.indexOf(version) >= SUPPORTED_VERSIONS.indexOf("0.5.0")
  ) {
    shaped.competitions = shaped.competitions.map((preview) =>
      withOpportunityRef(preview),
    );
  }

  return shaped;
}

/**
 * Builds the `OppRef` a v0.5 competition carries, reading the real record so
 * the title cannot drift from it.
 */
export function toOppRef(opportunity: Opportunity): OppRef {
  return {
    id: opportunity.id,
    title: opportunity.title,
    ...(opportunity.identifiers
      ? { identifiers: { ...opportunity.identifiers } }
      : {}),
  };
}

/**
 * Replaces a competition's `opportunityId` with an `opportunity` reference to
 * the same record, in the same key position. Throws on an unknown id, which
 * would be a dangling fixture reference.
 */
export function withOpportunityRef<T extends { opportunityId?: string }>(
  competition: T,
): Omit<T, "opportunityId"> & { opportunity: OppRef } {
  const opportunity = getById(competition.opportunityId ?? "");
  if (!opportunity) {
    throw new Error(
      `Competition references unknown opportunity ${competition.opportunityId}`,
    );
  }
  return Object.fromEntries(
    Object.entries(competition).map(([key, value]) =>
      key === "opportunityId"
        ? ["opportunity", toOppRef(opportunity)]
        : [key, value],
    ),
  ) as Omit<T, "opportunityId"> & { opportunity: OppRef };
}

/**
 * Looks up a fixture record by id, case-insensitively: UUIDs compare without
 * regard to case (RFC 4122) and the handler's id pattern accepts either, so an
 * uppercase form of a stored id must not read as missing.
 */
export function getById(id: string): Opportunity | undefined {
  const wanted = id.toLowerCase();
  return OPPORTUNITY_FIXTURES.find((opp) => opp.id.toLowerCase() === wanted);
}

/** Returns every fixture projected to the list (OpportunityBase) shape for a version. */
export function allForVersion(version: Version): WireOpportunity[] {
  return OPPORTUNITY_FIXTURES.map((opp) =>
    shapeOpportunityForVersion(opp, version, "list"),
  );
}
