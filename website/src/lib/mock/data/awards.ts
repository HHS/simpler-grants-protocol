/**
 * Hand-written award fixtures for the `/awards` endpoints. Every reference is
 * built from the other fixture modules, so none can dangle. The canonical
 * record mirrors the documented `AwardBase` example, except its references,
 * which derive from live fixture records on purpose: the example's own ids
 * exist only inside the example. Awards start at v0.4, and two fields vary by
 * version: `opportunity.identifiers`, which `OppRef` gained in v0.5, and the
 * top-level `customFields`, which `AwardBase` gained in v0.6 — see
 * `shapeAwardForVersion`.
 */

import { OPPORTUNITY_FIXTURES, toOppRef, usd } from "./fixtures";
import type { OppIds, Version } from "./fixtures";
import { isAtLeastVersion } from "./availability";
import { APPLICATION_FIXTURES, type Application } from "./applications";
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
import { CANONICAL_RECORD_ID } from "./ids";
import {
  CASCADE_WORKFORCE_ORG_ID,
  COASTAL_RESEARCH_ORG_ID,
  HRSA_ORG_ID,
  LAKESIDE_ARTS_ORG_ID,
  NSF_ORG_ID,
  PRAIRIE_BROADBAND_ORG_ID,
  RIVERSIDE_CHC_ORG_ID,
  orgRefCollection,
  type Identifier,
  type OrgRefCollection,
} from "./organizations";
import type {
  CustomField,
  DateRangeEvent,
  Money,
  SingleDateEvent,
} from "./fixtures";

/** The lifecycle status of an award (mirrors `Models.AwdStatus`). */
export interface AwdStatus {
  value: "awarded" | "completed" | "cancelled" | "custom";
  customValue?: string;
  description?: string;
}

/** Requested, awarded, and disbursed amounts (mirrors `Models.AwdFunding`). */
export interface AwdFunding {
  details?: string;
  requestedAmount?: Money;
  awardedAmount?: Money;
  disbursedAmount?: Money;
}

/** Award date and period of performance (mirrors `Models.AwdTimeline`). */
export interface AwdTimeline {
  awardDate?: SingleDateEvent;
  periodOfPerformance?: DateRangeEvent;
  otherDates?: Record<string, SingleDateEvent | DateRangeEvent>;
}

/**
 * Identifiers for an award (mirrors `Models.AwdIds`). `awd:us:fain` is a base
 * identifier with its own top-level key, never filed under `otherIds`, which
 * is only for registries the protocol does not define on the model.
 */
export interface AwdIds {
  systemId?: Identifier;
  "awd:us:fain"?: Identifier;
  otherIds?: Record<string, Identifier>;
}

/** A person's name (mirrors `Fields.Name`). */
export interface PersonName {
  prefix?: string;
  firstName: string;
  middleName?: string;
  lastName: string;
  suffix?: string;
}

/** An individual award recipient (mirrors `Models.AwdRecipientIndividual`). */
export interface AwdRecipientIndividual {
  name?: PersonName;
  identifiers?: {
    systemId?: Identifier;
    otherIds?: Record<string, Identifier>;
  };
  customFields?: Record<string, CustomField>;
}

/** A reference to an opportunity (mirrors `Models.OppRef`). */
export interface OppRef {
  id: string;
  title: string;
  identifiers?: OppIds;
}

/** A reference to an application (mirrors `Models.AppRef`). */
export interface AppRef {
  id: string;
  title: string;
}

/** A reference to an award (mirrors `Models.AwdRef`). */
export interface AwdRef {
  id: string;
  title: string;
  identifiers?: AwdIds;
}

/** An award in its fullest (`Models.AwardBase`) shape. */
export interface Award {
  id: string;
  title: string;
  identifiers?: AwdIds;
  description: string;
  status: AwdStatus;
  funding?: AwdFunding;
  keyDates?: AwdTimeline;
  opportunity?: OppRef;
  application?: AppRef;
  funders?: OrgRefCollection;
  recipientOrganizations?: OrgRefCollection;
  recipientIndividual?: AwdRecipientIndividual;
  parent?: AwdRef;
  source?: string;
  customFields?: Record<string, CustomField>;
  createdAt: string;
  lastModifiedAt: string;
}

/** The id Swagger UI pre-fills into the `awdId` box (see `./ids`). */
export const CANONICAL_AWARD_ID = CANONICAL_RECORD_ID;

/**
 * The id published on the `Models.AwardBase` example itself. It travels with
 * the rest of the reference in `./award-refs`, so the opportunity fixtures can
 * point at this award without importing this module, and is re-exported here
 * so each resource module still exposes its own `DOCUMENTED_*_ID` (the
 * `forms.ts` and `competitions.ts` pattern).
 */
export const DOCUMENTED_AWARD_ID = DOCUMENTED_AWARD_REF.id;

/**
 * Organization ids referenced below, aliased for readability at the call
 * sites. The values themselves live in `./organizations`, so they cannot
 * drift from the records they name.
 */
const HRSA = HRSA_ORG_ID;
const NSF = NSF_ORG_ID;
const RIVERSIDE_CHC = RIVERSIDE_CHC_ORG_ID;
const CASCADE_WORKFORCE = CASCADE_WORKFORCE_ORG_ID;
const LAKESIDE_ARTS = LAKESIDE_ARTS_ORG_ID;
const PRAIRIE_BROADBAND = PRAIRIE_BROADBAND_ORG_ID;
const COASTAL_RESEARCH = COASTAL_RESEARCH_ORG_ID;
const EXAMPLE_ORG = CANONICAL_RECORD_ID;

/** Builds a single-date award event. */
function awardedOn(date: string): SingleDateEvent {
  return {
    name: "Award date",
    eventType: "singleDate",
    date,
    description: "The date the award was issued.",
  };
}

/** Builds a period-of-performance date range. */
function performedOver(startDate: string, endDate: string): DateRangeEvent {
  return {
    name: "Period of performance",
    eventType: "dateRange",
    startDate,
    endDate,
    description: "The period during which the funded work is performed.",
  };
}

/** Builds an `OppRef` from an opportunity index, reading the real record. */
function oppRefFor(index: number): OppRef {
  const opportunity = OPPORTUNITY_FIXTURES[index];
  if (!opportunity) {
    throw new Error(`Award fixture references opportunity index ${index}`);
  }
  return toOppRef(opportunity);
}

/** Builds an `AppRef` from an application index, reading its real title. */
function appRefFor(index: number): AppRef {
  const application: Application | undefined = APPLICATION_FIXTURES[index];
  if (!application) {
    throw new Error(`Award fixture references application index ${index}`);
  }
  return { id: application.id, title: application.title };
}

/**
 * The fixture set: 11 awards spanning all four `AwdStatus` values. The
 * canonical record must carry the newest `lastModifiedAt` so it sorts first
 * under the list endpoint's default ordering.
 */
export const AWARD_FIXTURES: readonly Award[] = Object.freeze<Award[]>([
  // ---- The canonical record: the spec's documented AwardBase example ----
  {
    ...CANONICAL_AWARD_REF,
    description:
      "Supports facility upgrades at federally qualified health centers.",
    status: {
      value: "awarded",
      description: "Award has been issued and funds are being disbursed.",
    },
    // Verbatim from the spec's `AwardBase` example. It exceeds opportunity 0's
    // `maxAwardAmount` because the example was written against an opportunity
    // of its own; opportunity 0 is byte-pinned by the golden corpus and cannot
    // be widened to suit it. Every other award stays within its cap.
    funding: {
      requestedAmount: usd("500000.00"),
      awardedAmount: usd("450000.00"),
      disbursedAmount: usd("150000.00"),
    },
    keyDates: {
      awardDate: awardedOn("2026-03-01"),
      periodOfPerformance: performedOver("2026-04-01", "2027-03-31"),
    },
    opportunity: oppRefFor(0),
    application: appRefFor(0),
    funders: orgRefCollection(HRSA),
    recipientOrganizations: orgRefCollection(RIVERSIDE_CHC),
    source: "https://www.usaspending.gov/award/ASST_NON_H80CS00001",
    createdAt: "2026-03-01T00:00:00Z",
    // Must stay the newest in the set so this record leads `GET /awards`
    // under the default ordering — a test pins it. The spec's own example
    // says 2026-06-01, which would sort this record into the middle.
    lastModifiedAt: "2026-11-01T00:00:00Z",
  },

  // ---- The id published on the AwardBase example ----
  {
    ...DOCUMENTED_AWARD_REF,
    description:
      "Funds diagnostic equipment replacement at three critical access hospitals.",
    status: {
      value: "awarded",
      description: "Award has been issued and funds are being disbursed.",
    },
    funding: {
      requestedAmount: usd("310000.00"),
      awardedAmount: usd("295000.00"),
      disbursedAmount: usd("73750.00"),
    },
    keyDates: {
      awardDate: awardedOn("2026-05-15"),
      periodOfPerformance: performedOver("2026-06-01", "2028-05-31"),
    },
    opportunity: oppRefFor(12),
    funders: orgRefCollection(HRSA),
    recipientOrganizations: orgRefCollection(RIVERSIDE_CHC, {
      subrecipient: EXAMPLE_ORG,
    }),
    source: "https://www.usaspending.gov/award/ASST_NON_H80CS00002",
    createdAt: "2026-05-15T00:00:00Z",
    lastModifiedAt: "2026-06-28T00:00:00Z",
  },

  {
    ...CLEAN_ENERGY_AWARD_REF,
    description:
      "Supports a pilot-scale demonstration of a long-duration storage system.",
    status: {
      value: "awarded",
      description: "Award has been issued and funds are being disbursed.",
    },
    funding: {
      details: "Awarded in two tranches, contingent on year-one milestones.",
      requestedAmount: usd("520000.00"),
      awardedAmount: usd("480000.00"),
      disbursedAmount: usd("240000.00"),
    },
    keyDates: {
      awardDate: awardedOn("2026-06-10"),
      periodOfPerformance: performedOver("2026-07-01", "2029-06-30"),
      otherDates: {
        yearOneReport: {
          name: "Year one progress report",
          eventType: "singleDate",
          date: "2027-07-31",
          description: "Milestone report gating the second tranche",
        },
      },
    },
    opportunity: oppRefFor(7),
    application: appRefFor(4),
    funders: orgRefCollection(NSF),
    recipientOrganizations: orgRefCollection(COASTAL_RESEARCH),
    createdAt: "2026-06-10T00:00:00Z",
    lastModifiedAt: "2026-06-25T00:00:00Z",
  },

  {
    ...RURAL_BROADBAND_AWARD_REF,
    description:
      "Funds a feasibility study and network design for four rural counties.",
    status: {
      value: "completed",
      description: "The award's period of performance has ended.",
    },
    funding: {
      requestedAmount: usd("180000.00"),
      awardedAmount: usd("175000.00"),
      disbursedAmount: usd("175000.00"),
    },
    keyDates: {
      awardDate: awardedOn("2025-09-01"),
      periodOfPerformance: performedOver("2025-10-01", "2026-09-30"),
    },
    opportunity: oppRefFor(4),
    application: appRefFor(3),
    funders: orgRefCollection(HRSA),
    recipientOrganizations: orgRefCollection(PRAIRIE_BROADBAND),
    createdAt: "2025-09-01T00:00:00Z",
    lastModifiedAt: "2026-10-05T00:00:00Z",
  },

  {
    ...WORKFORCE_APPRENTICESHIP_AWARD_REF,
    description:
      "Supports 120 building-trades apprenticeships across three counties.",
    status: {
      value: "completed",
      description: "The award's period of performance has ended.",
    },
    funding: {
      requestedAmount: usd("125000.00"),
      awardedAmount: usd("115000.00"),
      disbursedAmount: usd("115000.00"),
    },
    keyDates: {
      // Opportunity 8 closed 2025-02-28, so the award cannot predate that.
      awardDate: awardedOn("2025-04-15"),
      periodOfPerformance: performedOver("2025-06-01", "2026-03-31"),
    },
    opportunity: oppRefFor(8),
    funders: orgRefCollection(HRSA, { passThrough: NSF }),
    recipientOrganizations: orgRefCollection(CASCADE_WORKFORCE),
    createdAt: "2025-04-15T00:00:00Z",
    lastModifiedAt: "2026-04-10T00:00:00Z",
  },

  {
    ...CLEAN_ENERGY_AMENDMENT_AWARD_REF,
    description:
      "Adds scope for grid-interconnection studies to the base demonstration award.",
    status: {
      value: "awarded",
      description: "Award has been issued and funds are being disbursed.",
    },
    funding: {
      requestedAmount: usd("300000.00"),
      awardedAmount: usd("275000.00"),
      disbursedAmount: usd("0.00"),
    },
    keyDates: {
      awardDate: awardedOn("2026-06-20"),
      periodOfPerformance: performedOver("2026-07-01", "2029-06-30"),
    },
    opportunity: oppRefFor(7),
    funders: orgRefCollection(NSF),
    recipientOrganizations: orgRefCollection(COASTAL_RESEARCH),
    // The parent is the base award above, pointing at the same reference it
    // is built from, so the two cannot disagree.
    parent: CLEAN_ENERGY_AWARD_REF,
    createdAt: "2026-06-20T00:00:00Z",
    lastModifiedAt: "2026-06-21T00:00:00Z",
  },

  {
    ...ARTS_CULTURE_AWARD_REF,
    description:
      "Supports the cataloguing and digitization of a regional folk-arts archive.",
    status: {
      value: "cancelled",
      description: "The award was terminated at the recipient's request.",
    },
    funding: {
      requestedAmount: usd("32000.00"),
      awardedAmount: usd("28000.00"),
      disbursedAmount: usd("12000.00"),
    },
    keyDates: {
      awardDate: awardedOn("2025-11-01"),
      periodOfPerformance: performedOver("2026-01-01", "2026-12-31"),
    },
    // No `application` reference: the fixtures hold no application to the
    // Arts & Culture opportunity, and an award must not point at an
    // application submitted to a different opportunity.
    opportunity: oppRefFor(10),
    funders: orgRefCollection(NSF),
    recipientOrganizations: orgRefCollection(LAKESIDE_ARTS),
    createdAt: "2025-11-01T00:00:00Z",
    lastModifiedAt: "2026-02-18T00:00:00Z",
  },

  {
    ...COASTAL_RESILIENCE_AWARD_REF,
    description:
      "Funds shoreline vulnerability mapping for twelve coastal municipalities.",
    status: {
      value: "cancelled",
      description:
        "The award was cancelled after the recipient declined the terms.",
    },
    funding: {
      requestedAmount: usd("78000.00"),
      awardedAmount: usd("70000.00"),
      disbursedAmount: usd("0.00"),
    },
    keyDates: { awardDate: awardedOn("2025-06-15") },
    opportunity: oppRefFor(6),
    funders: orgRefCollection(NSF),
    recipientOrganizations: orgRefCollection(COASTAL_RESEARCH),
    createdAt: "2025-06-15T00:00:00Z",
    lastModifiedAt: "2025-08-02T00:00:00Z",
  },

  {
    ...HEALTH_OUTREACH_AWARD_REF,
    description:
      "Continuation funding for mobile health outreach in three rural counties.",
    status: {
      value: "custom",
      customValue: "suspended",
      description: "Disbursements are paused pending a compliance review.",
    },
    funding: {
      requestedAmount: usd("62000.00"),
      awardedAmount: usd("55000.00"),
      disbursedAmount: usd("27500.00"),
    },
    keyDates: {
      awardDate: awardedOn("2026-01-20"),
      periodOfPerformance: performedOver("2026-02-01", "2027-01-31"),
    },
    opportunity: oppRefFor(9),
    funders: orgRefCollection(HRSA),
    recipientOrganizations: orgRefCollection(RIVERSIDE_CHC),
    customFields: {
      complianceHold: {
        name: "complianceHold",
        fieldType: "string",
        value: "Single-audit finding under review",
        description: "Why disbursements are paused",
      },
    },
    createdAt: "2026-01-20T00:00:00Z",
    lastModifiedAt: "2026-06-12T00:00:00Z",
  },

  {
    // The one award to a person: it carries `recipientIndividual` instead of
    // `recipientOrganizations` on purpose.
    ...CIVIC_TECH_AWARD_REF,
    description:
      "Twelve-month fellowship supporting a technologist embedded in a county benefits office.",
    status: {
      value: "awarded",
      description: "Award has been issued and funds are being disbursed.",
    },
    funding: {
      requestedAmount: usd("85000.00"),
      awardedAmount: usd("85000.00"),
      disbursedAmount: usd("21250.00"),
    },
    keyDates: {
      awardDate: awardedOn("2026-02-10"),
      periodOfPerformance: performedOver("2026-03-01", "2027-02-28"),
    },
    opportunity: oppRefFor(22),
    funders: orgRefCollection(NSF),
    recipientIndividual: {
      name: { prefix: "Dr.", firstName: "Grace", lastName: "Porter" },
      identifiers: {
        otherIds: {
          "person:orcid": {
            registry: { code: "person:orcid" },
            id: "0000-0002-1825-0097",
          },
        },
      },
      customFields: {
        hostInstitution: {
          name: "hostInstitution",
          fieldType: "string",
          value: "Ramsey County Human Services",
          description: "Where the fellow is embedded for the award period",
        },
      },
    },
    createdAt: "2026-02-10T00:00:00Z",
    lastModifiedAt: "2026-05-18T00:00:00Z",
  },

  {
    ...DIGITAL_LITERACY_AWARD_REF,
    description:
      "Funds device-lending and tutoring programs at eleven public libraries.",
    status: {
      value: "custom",
      customValue: "underAppeal",
      description:
        "The recipient has appealed a reduction in the awarded amount.",
    },
    funding: {
      requestedAmount: usd("42000.00"),
      awardedAmount: usd("38000.00"),
      disbursedAmount: usd("9500.00"),
    },
    keyDates: {
      awardDate: awardedOn("2026-04-05"),
      periodOfPerformance: performedOver("2026-05-01", "2027-04-30"),
    },
    opportunity: oppRefFor(14),
    funders: orgRefCollection(NSF),
    recipientOrganizations: orgRefCollection(EXAMPLE_ORG),
    createdAt: "2026-04-05T00:00:00Z",
    lastModifiedAt: "2026-05-30T00:00:00Z",
  },
]);

/** Looks up an award fixture by its exact id. */
export function getAwardById(id: string): Award | undefined {
  return AWARD_FIXTURES.find((award) => award.id === id);
}

/** Every award fixture, as a mutable copy the handlers can sort and page. */
export function allAwards(): Award[] {
  return [...AWARD_FIXTURES];
}

/**
 * Projects an award down to what a given protocol version declares. Two fields
 * vary: `AwardBase` gained the top-level `customFields` in v0.6, and `OppRef`
 * gained `opportunity.identifiers` in v0.5, so earlier versions must not carry
 * them. The earlier schemas would not catch a leak, because the conformance
 * validator strips `unevaluatedProperties`, so this shaping is the guarantee.
 *
 * The award, and its `opportunity` when that changes, are copied before each
 * delete, leaving the frozen fixtures untouched.
 */
export function shapeAwardForVersion(award: Award, version: Version): Award {
  let shaped = award;

  if (
    !isAtLeastVersion(version, "0.6.0") &&
    shaped.customFields !== undefined
  ) {
    shaped = { ...shaped };
    delete shaped.customFields;
  }

  if (
    !isAtLeastVersion(version, "0.5.0") &&
    shaped.opportunity?.identifiers !== undefined
  ) {
    const opportunity: OppRef = { ...shaped.opportunity };
    delete opportunity.identifiers;
    shaped = { ...shaped, opportunity };
  }

  return shaped;
}
