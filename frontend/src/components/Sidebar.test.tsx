// @vitest-environment jsdom
// Component tests for the sidebar: render it with fake saved chats and click like a user.

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { Sidebar } from "./Sidebar";

// The Codex tab loads categories on mount; answer with none.
beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response("[]")));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const chats = [
  { id: "c1", title: "Who is Rennala?", updated_at: new Date().toISOString() },
  { id: "c2", title: "Moonveil", updated_at: new Date().toISOString() },
];

function renderSidebar(overrides: Partial<Parameters<typeof Sidebar>[0]> = {}) {
  const props = {
    open: true,
    onClose: vi.fn(),
    user: { id: "u1", email: "tarnished@example.com" },
    authAvailable: true,
    onSignIn: vi.fn(),
    chats,
    chatsError: null,
    activeId: null,
    onNewChat: vi.fn(),
    onOpenChat: vi.fn(),
    onRename: vi.fn(async () => null),
    onDelete: vi.fn(async () => null),
    activeEntryId: null,
    onOpenEntry: vi.fn(),
    ...overrides,
  };
  render(<Sidebar {...props} />);
  return props;
}

describe("Sidebar chats", () => {
  it("renames a chat with the pencil button and Enter", async () => {
    const user = userEvent.setup();
    const props = renderSidebar();

    await user.click(screen.getByRole("button", { name: 'Rename "Moonveil"' }));
    const input = screen.getByRole("textbox", { name: "Chat title" });
    await user.clear(input);
    await user.type(input, "Moonveil katana{Enter}");

    await waitFor(() => expect(props.onRename).toHaveBeenCalledWith("c2", "Moonveil katana"));
    expect(props.onRename).toHaveBeenCalledTimes(1);
  });

  it("deletes a chat after confirming", async () => {
    const user = userEvent.setup();
    const props = renderSidebar();

    await user.click(screen.getByRole("button", { name: 'Delete "Moonveil"' }));
    await user.click(screen.getByRole("button", { name: "Delete" }));

    await waitFor(() => expect(props.onDelete).toHaveBeenCalledWith("c2"));
  });

  it("opens a chat when its title is clicked", async () => {
    const user = userEvent.setup();
    const props = renderSidebar();

    await user.click(screen.getByText("Who is Rennala?"));

    expect(props.onOpenChat).toHaveBeenCalledWith("c1");
  });

  it("closes with Escape", async () => {
    const user = userEvent.setup();
    const props = renderSidebar();

    await user.keyboard("{Escape}");

    expect(props.onClose).toHaveBeenCalledTimes(1);
  });
});
