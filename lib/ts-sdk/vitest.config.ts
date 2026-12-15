import { defineConfig } from "vitest/config";
import path from "path";

export default defineConfig({
  resolve: {
    alias: {
      "@": path.resolve(import.meta.dirname, "./src"),
      "@tsp-output": path.resolve(import.meta.dirname, "./tsp-output"),
      "@common-grants/sdk/schemas": path.resolve(import.meta.dirname, "./src/schemas"),
    },
  },
  test: {
    environment: "node",
    exclude: ["dist/**", "node_modules/**"],
    coverage: {
      provider: "v8",
      reporter: ["text", "json", "html"],
      exclude: [
        "node_modules/**",
        "dist/**",
        "examples/**",
        "src/schemas/generated/**",
        "__tests__/**",
        "**/*.test.ts",
        "**/*.spec.ts",
        "**/*.config.*",
      ],
      thresholds: {
        lines: 80,
        functions: 80,
        branches: 80,
        statements: 80,
      },
    },
    isolate: false,
  },
});
