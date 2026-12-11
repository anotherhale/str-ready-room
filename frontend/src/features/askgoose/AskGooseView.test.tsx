import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AskGooseView } from "./AskGooseView";
import { api } from "../../services/apiClient";
import type { JevAnswer } from "../../types";

vi.mock("../../services/apiClient", () => ({
  ApiError: class ApiError extends Error {},
  api: {
    getJevStatus: vi.fn(),
    askGoose: vi.fn(),
  },
}));

const answer: JevAnswer = {
  available: true,
  answer:
    "Basis: no measured time tracking; this uses task counts. Administrative work is 5 of 12 open tasks. [task:t1]",
  citations: [
    {
      citation_id: "task:t1",
      kind: "task",
      id: "t1",
      title: "Reconcile fuel card receipts",
      detail: "Flight Administration · open · overdue",
      task_id: "t1",
      owner_id: "maverick",
    },
  ],
  provider: "fake",
  provider_kind: "deterministic_fake",
  grounded: true,
  warnings: [],
  context_summary: {
    today: "2026-03-10",
    timezone: "America/New_York",
    squadron_id: "sqn-vfa101",
    squadron_name: "VFA-101 Detachment",
    item_counts: { task: 12, member: 14, team: 5, position: 6 },
    omitted: {},
    generated_at: "2026-03-10T13:00:00Z",
    basis: "task counts, recurrence, due dates, and planning effort estimates",
  },
  detail: null,
};

describe("AskGooseView", () => {
  beforeEach(() => {
    vi.mocked(api.getJevStatus).mockResolvedValue({
      available: true,
      provider: "fake",
      provider_kind: "deterministic_fake",
      detail: null,
    });
    vi.mocked(api.askGoose).mockResolvedValue(answer);
  });

  it("discloses the deterministic provider and renders a grounded cited answer", async () => {
    render(<AskGooseView onOpenTask={vi.fn()} />);

    expect(await screen.findByText(/Deterministic offline analysis/)).toBeInTheDocument();

    await userEvent.click(
      screen.getByRole("button", {
        name: /Where is my squadron spending the most time on administrative work/,
      }),
    );

    expect(await screen.findByText(/Grounded in cited records/)).toBeInTheDocument();
    expect(screen.getByText(/Administrative work is 5 of 12 open tasks/)).toBeInTheDocument();
    expect(api.askGoose).toHaveBeenCalledWith(
      expect.stringContaining("administrative work"),
      [],
    );
  });

  it("opens the underlying task when a citation is clicked", async () => {
    const onOpenTask = vi.fn();
    render(<AskGooseView currentUserId="maverick" onOpenTask={onOpenTask} />);
    await userEvent.click(
      screen.getByRole("button", {
        name: /Where is my squadron spending the most time on administrative work/,
      }),
    );
    await waitFor(() => expect(screen.getByText(/Grounded in cited records/)).toBeInTheDocument());

    await userEvent.click(screen.getAllByRole("button", { name: /Reconcile fuel card receipts/ })[0]);
    expect(onOpenTask).toHaveBeenCalledWith("t1");
  });

  it("does not open a citation owned by another user", async () => {
    const onOpenTask = vi.fn();
    vi.mocked(api.askGoose).mockResolvedValue({
      ...answer,
      citations: [{ ...answer.citations[0], owner_id: "goose" }],
    });
    render(<AskGooseView currentUserId="maverick" onOpenTask={onOpenTask} />);
    await userEvent.click(
      screen.getByRole("button", {
        name: /Where is my squadron spending the most time on administrative work/,
      }),
    );
    await waitFor(() => expect(screen.getByText(/Grounded in cited records/)).toBeInTheDocument());

    const citation = screen.getAllByRole("button", { name: /Reconcile fuel card receipts/ })[0];
    expect(citation).toBeDisabled();
    await userEvent.click(citation);
    expect(onOpenTask).not.toHaveBeenCalled();
  });

  it("reports a live model only after a live answer", async () => {
    vi.mocked(api.getJevStatus).mockResolvedValue({
      available: true,
      provider: "openhands/deepseek-v4.1-flash",
      provider_kind: "live",
      detail: null,
    });
    vi.mocked(api.askGoose).mockResolvedValue({
      ...answer,
      provider: "openhands/deepseek-v4.1-flash",
      provider_kind: "live",
    });

    render(<AskGooseView onOpenTask={vi.fn()} />);

    expect(
      await screen.findByText(/Live model configured: openhands\/deepseek-v4.1-flash/),
    ).toBeInTheDocument();

    await userEvent.click(
      screen.getByRole("button", {
        name: /Where is my squadron spending the most time on administrative work/,
      }),
    );

    expect(await screen.findAllByText(/Live model: openhands\/deepseek-v4.1-flash/)).not.toHaveLength(0);
  });

  it("reports no AI provider when the provider is disabled", async () => {
    vi.mocked(api.getJevStatus).mockResolvedValue({
      available: false,
      provider: "none",
      provider_kind: "none",
      detail: null,
    });

    render(<AskGooseView onOpenTask={vi.fn()} />);

    expect(await screen.findByText("No AI provider configured")).toBeInTheDocument();
    expect(screen.getByText("No AI provider configured").className).toContain("unavailable");
  });

  it("reports provider unavailable when the live call did not succeed", async () => {
    vi.mocked(api.getJevStatus).mockResolvedValue({
      available: true,
      provider: "openhands/deepseek-v4.1-flash",
      provider_kind: "live",
      detail: null,
    });
    vi.mocked(api.askGoose).mockResolvedValue({
      ...answer,
      available: false,
      answer: "ASK GOOSE could not reach its AI provider.",
      citations: [],
      provider: "openhands/deepseek-v4.1-flash",
      provider_kind: "live",
      grounded: false,
      warnings: ["Provider failure: The OpenHands LLM provider rejected the configured credential."],
    });

    render(<AskGooseView onOpenTask={vi.fn()} />);

    await userEvent.click(
      screen.getByRole("button", {
        name: /Where is my squadron spending the most time on administrative work/,
      }),
    );

    expect(await screen.findAllByText("Provider unavailable")).not.toHaveLength(0);
    expect(screen.getAllByText("Provider unavailable")[0].className).toContain("unavailable");
    expect(screen.queryByText(/Live model: openhands/)).not.toBeInTheDocument();
  });

  it("renders a Markdown briefing with headings, lists, tables, and citations", async () => {
    vi.mocked(api.askGoose).mockResolvedValue({
      ...answer,
      provider: "openhands/deepseek-v4.1-flash",
      provider_kind: "live",
      answer: [
        "## Administrative Workload",
        "",
        "**Administrative and mission-support work accounts for 5 of 12 open tasks (42%).**",
        "",
        "- Open tasks analysed: 12",
        "- Administrative work: 5",
        "",
        "### Where the load concentrates",
        "",
        "1. Flight Administration — 3 open tasks. [task:t1]",
        "2. Supply — 2 open tasks.",
        "",
        "| Category | Open |",
        "| --- | --- |",
        "| Flight Admin | 3 |",
        "",
        "> Recommendation, not a fact: protect mission hours.",
      ].join("\n"),
    });

    const onOpenTask = vi.fn();
    render(<AskGooseView currentUserId="maverick" onOpenTask={onOpenTask} />);

    await userEvent.click(
      screen.getByRole("button", {
        name: /Where is my squadron spending the most time on administrative work/,
      }),
    );

    expect(
      await screen.findByRole("heading", { level: 2, name: "Administrative Workload" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 3, name: "Where the load concentrates" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getAllByRole("list").length).toBeGreaterThanOrEqual(2);
    expect(screen.queryByText(/## Administrative Workload/)).not.toBeInTheDocument();

    await userEvent.click(screen.getAllByRole("button", { name: /Reconcile fuel card receipts/ })[0]);
    expect(onOpenTask).toHaveBeenCalledWith("t1");
  });

  it("keeps the answer card and provider indicator with an empty Markdown answer", async () => {
    vi.mocked(api.askGoose).mockResolvedValue({ ...answer, answer: "" });
    render(<AskGooseView onOpenTask={vi.fn()} />);

    await userEvent.click(
      screen.getByRole("button", {
        name: /Where is my squadron spending the most time on administrative work/,
      }),
    );

    expect(await screen.findByText(/Grounded in cited records/)).toBeInTheDocument();
    expect(screen.getAllByText(/Deterministic offline analysis/).length).toBeGreaterThan(0);
    expect(screen.getByRole("article")).toBeInTheDocument();
  });
});
