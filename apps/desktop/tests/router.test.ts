import { describe, it, expect } from "vitest";
import { parseDesktopRoute } from "../src/router";

describe("Desktop Router Adapter", () => {
  it("resolves session id from query params on /workspace", () => {
    const route = parseDesktopRoute("/workspace?session=session-123");
    expect(route.name).toBe("workspace");
    expect(route.sessionId).toBe("session-123");
  });

  it("defaults to dashboard on root path", () => {
    const route = parseDesktopRoute("/");
    expect(route.name).toBe("dashboard");
    expect(route.sessionId).toBeUndefined();
  });

  it("handles security route", () => {
    const route = parseDesktopRoute("/security");
    expect(route.name).toBe("security");
    expect(route.sessionId).toBeUndefined();
  });
});
