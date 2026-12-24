import { describe, expect, it } from "vitest";

import { relativeDay, toExchanges, type StoredMessage } from "./conversations";

const message = (role: StoredMessage["role"], content: string, extra = {}): StoredMessage => ({
  role,
  content,
  sources: [],
  cited: [],
  created_at: null,
  ...extra,
});

describe("toExchanges", () => {
  it("pairs each question with its answer, sources and citations", () => {
    const sources = [{ n: 1, title: "Rennala", section: "Lore", url: "u", similarity: 0.7 }];
    const exchanges = toExchanges([
      message("user", "Who is Rennala?"),
      message("assistant", "A queen [1].", { sources, cited: [1] }),
      message("user", "And her children?"),
      message("assistant", "Ranni, Radahn and Rykard."),
    ]);

    expect(exchanges.map((e) => [e.question, e.answer])).toEqual([
      ["Who is Rennala?", "A queen [1]."],
      ["And her children?", "Ranni, Radahn and Rykard."],
    ]);
    expect(exchanges[0]).toMatchObject({ status: "done", sources, cited: [1], error: null });
  });

  it("keeps a question whose answer is missing and skips stray answers", () => {
    const exchanges = toExchanges([
      message("assistant", "orphan"),
      message("user", "Unanswered?"),
    ]);

    expect(exchanges).toHaveLength(1);
    expect(exchanges[0]).toMatchObject({ question: "Unanswered?", answer: "" });
  });
});

describe("relativeDay", () => {
  const now = new Date(2026, 11, 24, 18, 0);

  it("says Yesterday, a weekday, or a date", () => {
    expect(relativeDay(new Date(2026, 11, 23, 9, 0).toISOString(), now)).toBe("Yesterday");
    expect(relativeDay(new Date(2026, 11, 20, 9, 0).toISOString(), now)).toMatch(/day$/);
    expect(relativeDay(new Date(2026, 10, 3).toISOString(), now)).toMatch(/3/);
    expect(relativeDay(new Date(2025, 10, 3).toISOString(), now)).toMatch(/2025/);
  });
});
