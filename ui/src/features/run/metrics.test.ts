import { describe, expect, it } from "vitest";

import { show } from "./Metrics";

describe("figures", () => {
  it("rounds money for display and leaves counts alone", () => {
    expect(show({ value: "0.08680866666666666666666666667", incomplete: false }, "$")).toBe("$0.086809");
    expect(show({ value: "0.012", incomplete: false }, "$")).toBe("$0.012");
    expect(show({ value: "5", incomplete: true }, "$")).toBe("$5 (incomplete)");
    expect(show({ value: 71522, incomplete: false })).toBe("71522");
  });

  it("never shows a small charge or an unknown one as zero", () => {
    expect(show({ value: "0.0000001", incomplete: false }, "$")).toBe("under $0.000001");
    expect(show({ value: "0", incomplete: false }, "$")).toBe("$0");
    expect(show({ value: null, incomplete: true }, "$")).toBe("unknown");
  });
});
