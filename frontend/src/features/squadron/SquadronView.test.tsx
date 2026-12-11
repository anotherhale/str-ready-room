import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SquadronView } from "./SquadronView";
import { api } from "../../services/apiClient";
import {
  makeSquadronMember,
  makeSquadronMemberTasks,
  makeSquadronOverview,
  makeTask,
} from "../../test/fixtures";

vi.mock("../../services/apiClient", () => ({
  ApiError: class ApiError extends Error {},
  api: {
    getSquadronOverview: vi.fn(),
    getSquadronMemberTasks: vi.fn(),
  },
}));

const onOpenTask = vi.fn();

function renderView(currentUserId = "maverick") {
  return render(<SquadronView currentUserId={currentUserId} onOpenTask={onOpenTask} />);
}

describe("SquadronView", () => {
  beforeEach(() => {
    onOpenTask.mockReset();
    vi.mocked(api.getSquadronOverview).mockResolvedValue(makeSquadronOverview());
    vi.mocked(api.getSquadronMemberTasks).mockImplementation(async (userId) => {
      if (userId === "iceman") {
        return makeSquadronMemberTasks({
          member: makeSquadronMember({
            user_id: "iceman",
            display_name: "Iceman Kazansky",
            role: "team_lead",
            team_ids: ["team-mx"],
            team_names: ["Maintenance"],
            duty_position_ids: [],
            duty_position_names: [],
            open_task_count: 1,
            overdue_task_count: 0,
          }),
          tasks: [
            makeTask({
              id: "mx-open",
              title: "Inspect ground support equipment",
              owner_id: "iceman",
              assignee: { kind: "user", id: "iceman" },
              scope: "team",
              team_id: "team-mx",
              urgency: "up_next",
              days_until_due: 3,
            }),
          ],
          total: 1,
        });
      }
      return makeSquadronMemberTasks();
    });
  });

  it("renders the squadron overview, roster, teams, duty positions, and unassigned work", async () => {
    renderView();

    expect(await screen.findByText(/5 open task\(s\), 1 overdue/)).toBeInTheDocument();
    expect(screen.getByText("Active members")).toBeInTheDocument();
    expect(screen.getByText("Unassigned / vacant")).toBeInTheDocument();
    expect(screen.getAllByText("Goose Bradshaw").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Operations").length).toBeGreaterThan(0);
    expect(screen.getByText("Safety Officer")).toBeInTheDocument();
    expect(screen.getByText("Vacant")).toBeInTheDocument();
    expect(screen.getByText("Consolidate monthly readiness report")).toBeInTheDocument();
    expect(screen.getByText(/Counts reflect the tasks you are authorized to see/)).toBeInTheDocument();
  });

  it("selects the first member and loads their tasks; selecting another reloads", async () => {
    renderView();

    await waitFor(() =>
      expect(api.getSquadronMemberTasks).toHaveBeenCalledWith("goose", {
        status: "open",
        overdue: false,
      }),
    );
    expect(await screen.findByText("Prepare Monday morning detachment brief")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /Iceman Kazansky/ }));

    await waitFor(() =>
      expect(api.getSquadronMemberTasks).toHaveBeenCalledWith("iceman", {
        status: "open",
        overdue: false,
      }),
    );
    expect(await screen.findByText("Inspect ground support equipment")).toBeInTheDocument();
  });

  it("filters the roster by search and team", async () => {
    renderView();
    await screen.findByText(/5 open task\(s\), 1 overdue/);
    const roster = screen.getByLabelText("Squadron roster");

    await userEvent.type(screen.getByLabelText("Search roster"), "Iceman");
    expect(within(roster).queryByText("Goose Bradshaw")).not.toBeInTheDocument();
    expect(within(roster).getByText("Iceman Kazansky")).toBeInTheDocument();

    await userEvent.clear(screen.getByLabelText("Search roster"));
    await userEvent.selectOptions(screen.getByLabelText("Filter by team"), "team-mx");
    expect(within(roster).queryByText("Goose Bradshaw")).not.toBeInTheDocument();
    expect(within(roster).getByText("Iceman Kazansky")).toBeInTheDocument();
  });

  it("passes status and overdue filters to the member task query", async () => {
    renderView();
    await screen.findByText(/5 open task\(s\), 1 overdue/);

    await userEvent.click(screen.getByRole("button", { name: "Completed" }));
    await waitFor(() =>
      expect(api.getSquadronMemberTasks).toHaveBeenCalledWith("goose", {
        status: "completed",
        overdue: false,
      }),
    );

    await userEvent.click(screen.getByRole("button", { name: "Overdue only" }));
    await waitFor(() =>
      expect(api.getSquadronMemberTasks).toHaveBeenCalledWith("goose", {
        status: "completed",
        overdue: true,
      }),
    );
  });

  it("shows task details and only offers Open task for tasks the viewer owns", async () => {
    renderView("goose");
    await screen.findByText("Prepare Monday morning detachment brief");

    expect(screen.queryByRole("button", { name: "Open task" })).not.toBeInTheDocument();

    await userEvent.click(screen.getAllByRole("button", { name: "Details" })[0]);
    expect(
      screen.getByText("Weekly brief: flying schedule, maintenance status, and admin items."),
    ).toBeInTheDocument();
    expect(screen.getByText(/estimate, not measured time/)).toBeInTheDocument();
  });

  it("opens an owned task through the existing task dialog callback", async () => {
    renderView("maverick");
    await screen.findByText("Prepare Monday morning detachment brief");

    await userEvent.click(screen.getAllByRole("button", { name: "Open task" })[0]);
    expect(onOpenTask).toHaveBeenCalledWith("ops-overdue");
  });

  it("shows an empty selection state when the roster has no members", async () => {
    vi.mocked(api.getSquadronOverview).mockResolvedValue(
      makeSquadronOverview({
        active_member_count: 0,
        members: [],
        teams: [],
        duty_positions: [],
        unassigned_tasks: [],
        open_task_count: 0,
        overdue_task_count: 0,
        unassigned_task_count: 0,
      }),
    );
    renderView();

    expect(await screen.findByText("Select a squadron member to see their tasks.")).toBeInTheDocument();
    expect(screen.getByText("No members match this search.")).toBeInTheDocument();
    expect(screen.getByText("No unassigned squadron tasks.")).toBeInTheDocument();
  });

  it("shows an error with a retry path when the overview cannot load", async () => {
    vi.mocked(api.getSquadronOverview).mockRejectedValueOnce(new Error("offline"));
    renderView();

    expect(await screen.findByText("Unable to load the squadron view.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });
});
