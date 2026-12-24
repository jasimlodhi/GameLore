import { afterEach, describe, expect, it, vi } from "vitest";

import { ChatHttpError, SseParser, streamChat, type ChatEvent } from "./chatStream";

function sse(event: string, data: unknown): string {
  return `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
}

/** A fetch Response whose body arrives in the given pieces. */
function streamingResponse(pieces: string[], status = 200): Response {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const piece of pieces) controller.enqueue(encoder.encode(piece));
      controller.close();
    },
  });
  return new Response(body, { status, headers: { "content-type": "text/event-stream" } });
}

async function collect(question = "Who is Ranni?"): Promise<ChatEvent[]> {
  const events: ChatEvent[] = [];
  for await (const event of streamChat(question)) events.push(event);
  return events;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("SseParser", () => {
  it("returns events only once they are complete, even when split mid-line", () => {
    const parser = new SseParser();
    const full = sse("token", { text: "Hel" }) + sse("token", { text: "lo" });

    const first = parser.feed(full.slice(0, 20));
    const second = parser.feed(full.slice(20));

    expect(first).toEqual([]);
    expect(second.map((e) => JSON.parse(e.data).text)).toEqual(["Hel", "lo"]);
  });

  it("handles CRLF line endings, comments and multi-line data", () => {
    const parser = new SseParser();
    const events = parser.feed(": keep-alive\r\n\r\nevent: x\r\ndata: a\r\ndata: b\r\n\r\n");

    expect(events).toEqual([{ event: "x", data: "a\nb" }]);
  });
});

describe("streamChat", () => {
  it("parses sources, tokens and done from a chunked stream", async () => {
    const body =
      sse("sources", [{ n: 1, title: "Ranni", section: "Lore", url: "u", similarity: 0.7 }]) +
      sse("token", { text: "Ranni is a " }) +
      sse("token", { text: "witch [1]." }) +
      sse("done", { cited: [1], finish_reason: "stop", usage: {} });
    const fetchMock = vi.fn().mockResolvedValue(
      streamingResponse([body.slice(0, 50), body.slice(50, 51), body.slice(51)]),
    );
    vi.stubGlobal("fetch", fetchMock);

    const events = await collect();

    expect(events.map((e) => e.type)).toEqual(["sources", "token", "token", "done"]);
    expect(events[3]).toEqual({ type: "done", cited: [1], finishReason: "stop" });
    const [, init] = fetchMock.mock.calls[0];
    expect(fetchMock.mock.calls[0][0]).toBe("/api/chat");
    expect(JSON.parse(init.body)).toEqual({ question: "Who is Ranni?" });
  });

  it("passes on an error event with its retry time", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        streamingResponse([
          sse("sources", []),
          sse("error", { message: "Rate limited.", retry_after: 3 }),
        ]),
      ),
    );

    const events = await collect();

    expect(events[1]).toEqual({ type: "error", message: "Rate limited.", retryAfter: 3 });
  });

  it("ignores unknown event types", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(streamingResponse([sse("future-thing", {}), sse("token", { text: "ok" })])),
    );

    expect((await collect()).map((e) => e.type)).toEqual(["token"]);
  });

  it("throws ChatHttpError with FastAPI's detail message before streaming", async () => {
    vi.stubGlobal(
      "fetch",
      // A body can be read only once, so build a fresh Response for each call.
      vi.fn(
        async () =>
          new Response(JSON.stringify({ detail: "The knowledge base is unavailable." }), {
            status: 503,
          }),
      ),
    );

    await expect(collect()).rejects.toThrow(ChatHttpError);
    await expect(collect()).rejects.toThrow("The knowledge base is unavailable.");
  });

  it("uses the first validation message for 422", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: [{ msg: "String should have at most 500 characters" }] }), {
          status: 422,
        }),
      ),
    );

    await expect(collect()).rejects.toThrow("at most 500 characters");
  });

  it("reports an unreachable server when a proxy answers 5xx without JSON", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("", { status: 500 })));

    await expect(collect()).rejects.toThrow("not reachable");
  });
});
