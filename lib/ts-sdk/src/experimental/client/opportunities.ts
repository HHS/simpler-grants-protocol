/**
 * Opportunities namespace for the experimental `VersionedClient`.
 */

import { z } from "zod";
import type { Client, FetchManyOptions } from "../../client/client.js";
import { parseBatch } from "../../client/results.js";
import type { ListResult, SearchResult } from "../../client/results.js";
import {
  FilteredSchema,
  OkSchema,
  OppFiltersSchema,
  PaginatedSchema,
} from "../../schemas/index.js";
import { classifyFilters } from "../../extensions/custom-filters.js";
import type { OppSearchRequest } from "../../types.js";
import { ApiError, parseJson } from "../../client/errors.js";

const BASE_PATH = "/common-grants/opportunities";

/**
 * Options for `list()`. Items are parsed with the client's version schema.
 *
 * @experimental May change in any minor release.
 */
export type VersionedListOptions = Omit<FetchManyOptions, "schema" | "method" | "body">;

/**
 * Options for `search()`. Items are parsed with the client's version schema.
 *
 * @experimental May change in any minor release.
 */
export interface VersionedSearchOptions extends VersionedListOptions {
  /** Text query to search for in opportunity titles and descriptions */
  query?: string;
  /**
   * Flat filter bag (filter name to `{ operator, value }`), classified into the
   * request body as in `client.opportunities.search`. An invalid value throws
   * `FilterError` before the request is sent.
   */
  filters?: Record<string, { operator: string; value: unknown }>;
}

/**
 * Reads opportunities with one protocol version's schemas.
 *
 * Parsing follows `client.opportunities`: `get()` is fail-hard, while
 * `list()` and `search()` partition bad rows into `errors` unless
 * `onParseError: "throw"` is set.
 *
 * @experimental May change in any minor release.
 */
export class VersionedOpportunities<TBase, TDetails> {
  constructor(
    private readonly client: Client,
    private readonly baseSchema: z.ZodType<TBase, unknown>,
    private readonly detailsSchema: z.ZodType<TDetails, unknown>
  ) {}

  /**
   * Get an opportunity by ID, parsed with the version's details schema.
   *
   * @throws {ApiError} If the API answers with a non-2xx status or a body that isn't JSON
   * @throws {ZodError} If the response does not parse
   */
  async get(id: string, options?: { signal?: AbortSignal }): Promise<TDetails> {
    const response = await this.client.get(`${BASE_PATH}/${encodeURIComponent(id)}`, options);
    if (!response.ok) {
      throw await ApiError.fromResponse(response, `Failed to get opportunity ${id}`);
    }
    const json = await parseJson(response, `Failed to get opportunity ${id}`);
    return OkSchema(this.detailsSchema).parse(json).data as TDetails;
  }

  /**
   * List opportunities, auto-paginating unless `page` is set.
   *
   * @throws {ApiError} If the API answers with a non-2xx status or a body that isn't JSON
   */
  async list(options?: VersionedListOptions): Promise<ListResult<TBase>> {
    if (options?.page === undefined) {
      return this.client.fetchMany(BASE_PATH, { ...options, schema: this.baseSchema });
    }

    const params: Record<string, number> = { page: options.page };
    if (options.pageSize) params.pageSize = options.pageSize;
    const response = await this.client.get(BASE_PATH, { params, signal: options.signal });
    if (!response.ok) {
      throw await ApiError.fromResponse(response, `Failed to list opportunities`);
    }
    const json = await parseJson(response, `Failed to list opportunities`);
    const envelope = PaginatedSchema(z.unknown()).parse(json);
    const { items, errors } = parseBatch(this.baseSchema, envelope.items, options.onParseError);
    return { ...envelope, items, errors };
  }

  /**
   * Search opportunities, auto-paginating unless `page` is set.
   *
   * @throws {FilterError} If a filter value is invalid (before any request)
   * @throws {ApiError} If the API answers with a non-2xx status or a body that isn't JSON
   */
  async search(options?: VersionedSearchOptions): Promise<SearchResult<TBase>> {
    const { query, filters, ...fetchOptions } = options ?? {};
    const body: OppSearchRequest = {};
    if (query) body.search = query;
    if (filters) body.filters = classifyFilters({}, "opportunities", "search", filters);

    if (fetchOptions.page === undefined) {
      const result = await this.client.fetchMany(`${BASE_PATH}/search`, {
        ...fetchOptions,
        method: "POST",
        body: body as Record<string, unknown>,
        schema: this.baseSchema,
      });
      return result as unknown as SearchResult<TBase>;
    }

    const { page, pageSize, signal, onParseError } = fetchOptions;
    const response = await this.client.post(
      `${BASE_PATH}/search`,
      { ...body, pagination: { page, ...(pageSize && { pageSize }) } },
      { signal }
    );
    if (!response.ok) {
      throw await ApiError.fromResponse(response, `Failed to search opportunities`);
    }
    const json = await parseJson(response, `Failed to search opportunities`);
    const envelope = FilteredSchema(z.unknown(), OppFiltersSchema).parse(json);
    const { items, errors } = parseBatch(this.baseSchema, envelope.items, onParseError);
    return { ...envelope, items, errors } as unknown as SearchResult<TBase>;
  }
}
