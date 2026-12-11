import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import {
  MarkdownRenderer,
  safeUrlTransform,
  type MarkdownCitationContext,
} from "./MarkdownRenderer";
import type { JevCitation } from "../../types";

const taskCitation: JevCitation = {
  citation_id: "task:t1",
  kind: "task",
  id: "t1",
  title: "Reconcile fuel card receipts",
  detail: "Flight Administration · open · overdue",
  task_id: "t1",
  owner_id: "maverick",
};

function makeCitationContext(
  overrides: Partial<MarkdownCitationContext> = {},
): MarkdownCitationContext {
  return {
    citationsById: new Map([[taskCitation.citation_id, taskCitation]]),
    canOpen: () => true,
    onOpen: vi.fn(),
    ...overrides,
  };
}

describe("MarkdownRenderer", () => {
  it("renders headings as real heading elements, not literal Markdown", () => {
    render(
      <MarkdownRenderer
        content={"# Operational Summary\n\n## Administrative Load\n\n### Details"}
      />,
    );

    expect(
      screen.getByRole("heading", { level: 1, name: "Operational Summary" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { level: 2, name: "Administrative Load" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 3, name: "Details" })).toBeInTheDocument();
    expect(screen.queryByText(/# Operational Summary/)).not.toBeInTheDocument();
  });

  it("renders bold, italic, and strikethrough formatting", () => {
    const { container } = render(
      <MarkdownRenderer content={"This is **bold**, *italic*, and ~~removed~~."} />,
    );

    expect(container.querySelector("strong")).toHaveTextContent("bold");
    expect(container.querySelector("em")).toHaveTextContent("italic");
    expect(container.querySelector("del")).toHaveTextContent("removed");
  });

  it("renders ordered, unordered, and nested lists", () => {
    const { container } = render(
      <MarkdownRenderer
        content={"1. First\n2. Second\n   - nested a\n   - nested b\n\n- bullet\n"}
      />,
    );

    const ordered = container.querySelector("ol");
    expect(ordered).not.toBeNull();
    const topLevelItems = Array.from(ordered!.children).filter((el) => el.tagName === "LI");
    expect(topLevelItems).toHaveLength(2);
    expect(ordered!.querySelector("ul li")).toHaveTextContent("nested a");

    const bullet = container.querySelector(".markdown-body > ul");
    expect(bullet).not.toBeNull();
    expect(bullet!.textContent).toContain("bullet");
  });

  it("renders tables inside a responsive overflow wrapper", () => {
    const { container } = render(
      <MarkdownRenderer
        content={"| Category | Count |\n| --- | --- |\n| Admin | 5 |\n| Mission | 7 |"}
      />,
    );

    const table = screen.getByRole("table");
    expect(within(table).getByRole("columnheader", { name: "Category" })).toBeInTheDocument();
    expect(within(table).getAllByRole("row")).toHaveLength(3);
    expect(table.parentElement?.className).toContain("markdown-table-wrap");
    expect(container.querySelector(".markdown-table-wrap")).not.toBeNull();
  });

  it("renders fenced code blocks with highlighting and inline code", () => {
    const { container } = render(
      <MarkdownRenderer content={"Use `npm test`.\n\n```js\nconst x = 1;\n```"} />,
    );

    expect(container.querySelector("p code")).toHaveTextContent("npm test");
    const block = container.querySelector("pre code");
    expect(block).toHaveTextContent("const x = 1;");
    expect(block?.className).toContain("hljs");
  });

  it("renders validated citations as clickable chips tied to the source", async () => {
    const context = makeCitationContext();
    render(
      <MarkdownRenderer content={"Administrative work is 5 of 12. [task:t1]"} citationContext={context} />,
    );

    const chip = screen.getByRole("button", { name: "Reconcile fuel card receipts" });
    expect(chip).toHaveClass("citation-chip");
    await userEvent.click(chip);
    expect(context.onOpen).toHaveBeenCalledWith(taskCitation);
  });

  it("leaves unvalidated citation tokens as plain text", () => {
    render(<MarkdownRenderer content={"Unknown [task:zzz] stays text."} citationContext={makeCitationContext()} />);

    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.getByText(/\[task:zzz\]/)).toBeInTheDocument();
  });

  it("disables a citation chip when the cited task cannot be opened", () => {
    render(
      <MarkdownRenderer
        content={"[task:t1]"}
        citationContext={makeCitationContext({ canOpen: () => false })}
      />,
    );

    expect(screen.getByRole("button", { name: /Reconcile fuel card receipts/ })).toBeDisabled();
  });

  it("opens external links in a new tab with a safe rel", () => {
    render(<MarkdownRenderer content={"[OpenHands](https://docs.openhands.dev/)"} />);

    const link = screen.getByRole("link", { name: "OpenHands" });
    expect(link).toHaveAttribute("href", "https://docs.openhands.dev/");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", expect.stringContaining("noopener"));
  });

  it("drops raw HTML and refuses unsafe link protocols", () => {
    const { container } = render(
      <MarkdownRenderer
        content={
          '<script>alert(1)</script>\n\n<img src="x" onerror="alert(2)">\n\n' +
          "[bad](javascript:alert(3))\n\n[data](data:text/html;base64,PHNjcmlwdD4=)"
        }
      />,
    );

    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector('a[href^="javascript"]')).toBeNull();
    expect(container.querySelector('a[href^="data"]')).toBeNull();
    expect(screen.queryByText("alert(1)")).not.toBeInTheDocument();
  });

  it("neutralises remote images so record-derived text cannot beacon out", () => {
    const { container } = render(
      <MarkdownRenderer content={"![tracker pixel](https://tracker.example/pixel.png)"} />,
    );

    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText("[image: tracker pixel]")).toBeInTheDocument();
  });

  it("keeps citation tokens inside code literal", () => {
    const { container } = render(
      <MarkdownRenderer
        content={"`[task:t1]`\n\n```\n[task:t1]\n```"}
        citationContext={makeCitationContext()}
      />,
    );

    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(container.querySelector("code")).toHaveTextContent("[task:t1]");
  });

  it("does not nest a citation chip inside a link", () => {
    const { container } = render(
      <MarkdownRenderer
        content={"[link [task:t1] inside](https://ok.example)"}
        citationContext={makeCitationContext()}
      />,
    );

    expect(screen.getByRole("link", { name: /link \[task:t1\] inside/ })).toBeInTheDocument();
    expect(container.querySelector("a button")).toBeNull();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("renders an unknown fenced language without throwing", () => {
    const { container } = render(<MarkdownRenderer content={"```notalang\nsome text\n```"} />);

    expect(container.querySelector("pre code")).toHaveTextContent("some text");
  });

  it("handles empty and malformed Markdown without crashing", () => {
    const { container, rerender } = render(<MarkdownRenderer content="" />);
    expect(container.querySelector(".markdown-body")).not.toBeNull();

    rerender(<MarkdownRenderer content={"```js\nconst x = 1;"} />);
    expect(container.querySelector("pre")).not.toBeNull();

    rerender(<MarkdownRenderer content={"**unclosed bold"} />);
    expect(container.textContent).toContain("unclosed bold");
  });

  it("renders GitHub-flavored task lists", () => {
    const { container } = render(<MarkdownRenderer content={"- [x] Done\n- [ ] Todo"} />);

    const checkboxes = container.querySelectorAll<HTMLInputElement>('input[type="checkbox"]');
    expect(checkboxes).toHaveLength(2);
    expect(checkboxes[0].checked).toBe(true);
    expect(container.querySelector("li.task-list-item")).not.toBeNull();
  });

  it("allows safe protocols and rejects unsafe ones", () => {
    expect(safeUrlTransform("https://example.com")).toBe("https://example.com");
    expect(safeUrlTransform("/tasks/1")).toBe("/tasks/1");
    expect(safeUrlTransform("mailto:ops@example.com")).toBe("mailto:ops@example.com");
    expect(safeUrlTransform("javascript:alert(1)")).toBe("");
    expect(safeUrlTransform("  java\tscript:alert(1)")).toBe("");
    expect(safeUrlTransform("data:text/html,x")).toBe("");
    expect(safeUrlTransform("vbscript:msgbox(1)")).toBe("");
    expect(safeUrlTransform("file:///etc/passwd")).toBe("");
    expect(safeUrlTransform("blob:https://example.com/x")).toBe("");
    expect(safeUrlTransform("%6Aavascript:alert(1)")).toBe("");
    expect(safeUrlTransform("//example.com/x")).toBe("//example.com/x");
    expect(safeUrlTransform("#section")).toBe("#section");
  });
});
