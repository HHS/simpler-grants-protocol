import { describe, it, expect, vi, beforeEach } from "vitest";
import { Command } from "commander";
import { previewCommand } from "../../commands/preview/preview";
import { checkCommand } from "../../commands/check/check";

// Mock console.error and process.exit
const mockConsoleError = vi.spyOn(console, "error").mockImplementation(() => {});
const mockProcessExit = vi.spyOn(process, "exit").mockImplementation(() => undefined as never);

describe("Command Error Handling", () => {
  let program: Command;

  beforeEach(() => {
    program = new Command();
    mockConsoleError.mockClear();
    mockProcessExit.mockClear();
  });

  describe("preview command", () => {
    beforeEach(() => {
      previewCommand(program);
    });

    it("should handle invalid UI option", async () => {
      const previewCmd = program.commands.find(cmd => cmd.name() === "preview")!;
      await previewCmd.parseAsync(["node", "test", "spec.tsp"]);

      expect(mockProcessExit).toHaveBeenCalledWith(1);
    });
  });

  describe("check command", () => {
    beforeEach(() => {
      checkCommand(program);
    });

    it("should handle invalid API URL", async () => {
      const checkCmd = program.commands.find(cmd => cmd.name() === "check")!;
      await checkCmd.parseAsync(["node", "test", "api", "not-a-url", "spec.tsp"]);

      expect(mockConsoleError).toHaveBeenCalledWith(
        "Validation error:",
        expect.stringContaining("Invalid URL")
      );
      expect(mockProcessExit).toHaveBeenCalledWith(1);
    });
  });
});
