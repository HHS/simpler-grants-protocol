/**
 * Shared base for API resource namespaces (opportunities today; organizations,
 * applications, awards as they land).
 */

import { z } from "zod";
import type { Client } from "../client.js";
import type { PluginRoutes } from "../../extensions/types.js";
import { ApiError, parseJson } from "../errors.js";

export abstract class Resource<TItem> {
  constructor(
    protected readonly client: Client,
    protected readonly boundSchema: z.ZodType<TItem, unknown>,
    protected readonly routes?: PluginRoutes
  ) {}

  /**
   * Shared write primitive: the body is validated before the request (throws),
   * the single response is parsed fail-hard. Write/action verbs on subclasses
   * (e.g. `replace()`, `submit()`) are one-liners over this.
   */
  protected async mutate<TRes>(
    method: "post" | "put" | "patch",
    path: string,
    body: unknown,
    opts: {
      requestSchema?: z.ZodType;
      responseSchema: z.ZodType<TRes, unknown>;
    }
  ): Promise<TRes> {
    const payload: unknown = opts.requestSchema ? opts.requestSchema.parse(body) : body;
    const response = await this.client[method](path, payload);

    if (!response.ok) {
      throw await ApiError.fromResponse(response, `Failed to ${method.toUpperCase()} ${path}`);
    }

    const json = await parseJson(response, `Failed to ${method.toUpperCase()} ${path}`);
    return opts.responseSchema.parse(json);
  }
}
