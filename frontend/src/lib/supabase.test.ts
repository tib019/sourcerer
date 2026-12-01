import { describe, expect, it } from "vitest";
import { authEnabled, configuredProviders } from "./supabase";

describe("supabase/auth config", () => {
  it("ohne Env ist Auth aus (Offline-Demo, E2E)", () => {
    expect(authEnabled).toBe(false);
  });

  it("Default-Provider: GitHub + Google", () => {
    expect(configuredProviders(undefined)).toEqual(["github", "google"]);
    expect(configuredProviders("  ")).toEqual(["github", "google"]);
  });

  it("filtert Unbekanntes, normalisiert, dedupliziert", () => {
    expect(configuredProviders(" GitHub, facebook ,github")).toEqual(["github"]);
    expect(configuredProviders("google")).toEqual(["google"]);
  });

  it("nur Unbekanntes → Fallback auf Default statt leerem Login", () => {
    expect(configuredProviders("facebook")).toEqual(["github", "google"]);
  });
});
