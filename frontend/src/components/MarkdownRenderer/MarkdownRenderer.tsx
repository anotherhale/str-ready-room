import { Component, useMemo, type ErrorInfo, type ReactNode } from "react";
import Markdown, { type Components, type Options } from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import remarkGfm from "remark-gfm";

import type { JevCitation } from "../../types";

/**
 * Renders model-authored Markdown as safe, structured content.
 *
 * Raw HTML is dropped (`skipHtml`), URLs are restricted to http(s)/mailto/tel
 * and relative targets, remote images are neutralised (no automatic outbound
 * requests from record-derived text), and citation tokens are only turned into
 * interactive chips when the id is present in the server-validated set.
 */

const CITATION_TOKEN = /\[((?:task|series|member|team|position|squadron):[A-Za-z0-9_-]+)\]/g;
const CITATION_HREF_PREFIX = "citation:";

export interface MarkdownCitationContext {
  citationsById: Map<string, JevCitation>;
  canOpen: (citation: JevCitation) => boolean;
  onOpen: (citation: JevCitation) => void;
}

export interface MarkdownRendererProps {
  content: string;
  citationContext?: MarkdownCitationContext;
  className?: string;
}

interface MdastNode {
  type: string;
  value?: string;
  url?: string;
  children?: MdastNode[];
}

type RemarkPlugins = NonNullable<Options["remarkPlugins"]>;
type RehypePlugins = NonNullable<Options["rehypePlugins"]>;

function createCitationPlugin(citationsById: Map<string, JevCitation>) {
  return function citationPlugin() {
    return (tree: MdastNode) => {
      splitCitations(tree, citationsById);
    };
  };
}

function splitCitations(node: MdastNode, citationsById: Map<string, JevCitation>): void {
  if (!Array.isArray(node.children)) return;
  const next: MdastNode[] = [];
  for (const child of node.children) {
    if (child.type === "text" && typeof child.value === "string") {
      next.push(...textToCitationNodes(child.value, citationsById));
      continue;
    }
    // Citation tokens inside code are literal; never linkify them. Links are
    // skipped too so a token cannot become a <button> nested inside an <a>.
    if (
      child.type !== "code" &&
      child.type !== "inlineCode" &&
      child.type !== "link" &&
      child.type !== "linkReference"
    ) {
      splitCitations(child, citationsById);
    }
    next.push(child);
  }
  node.children = next;
}

function textToCitationNodes(value: string, citationsById: Map<string, JevCitation>): MdastNode[] {
  const nodes: MdastNode[] = [];
  const regex = new RegExp(CITATION_TOKEN.source, "g");
  let cursor = 0;
  let match: RegExpExecArray | null;
  while ((match = regex.exec(value)) !== null) {
    const citation = citationsById.get(match[1]);
    if (!citation) continue;
    if (match.index > cursor) nodes.push({ type: "text", value: value.slice(cursor, match.index) });
    nodes.push({
      type: "link",
      url: `${CITATION_HREF_PREFIX}${match[1]}`,
      children: [{ type: "text", value: match[0] }],
    });
    cursor = match.index + match[0].length;
  }
  if (nodes.length === 0) return [{ type: "text", value }];
  if (cursor < value.length) nodes.push({ type: "text", value: value.slice(cursor) });
  return nodes;
}

export function safeUrlTransform(url: string): string {
  const trimmed = url.trim();
  if (trimmed.startsWith(CITATION_HREF_PREFIX)) return trimmed;
  // Strip whitespace/control characters before scheme detection so tricks like
  // "java\tscript:" cannot slip past.
  const compact = trimmed.replace(/[\u0000-\u0020]+/g, "");
  const scheme = /^([a-z][a-z0-9+.-]*):/i.exec(compact);
  if (scheme) {
    const protocol = scheme[1].toLowerCase();
    if (protocol === "http" || protocol === "https" || protocol === "mailto" || protocol === "tel") {
      return trimmed;
    }
    return "";
  }
  // No valid scheme. Reject a colon that appears before any path/query/fragment
  // marker (react-markdown's default rule) so encoded scheme tricks cannot
  // resolve as something other than a relative path.
  const colon = compact.indexOf(":");
  if (colon !== -1) {
    const delimiter = compact.search(/[/?#]/);
    if (delimiter === -1 || colon < delimiter) return "";
  }
  return trimmed; // relative path, anchor, or protocol-relative URL
}

class MarkdownErrorBoundary extends Component<
  { fallback: ReactNode; children: ReactNode },
  { failed: boolean }
> {
  state = { failed: false };

  static getDerivedStateFromError(): { failed: boolean } {
    return { failed: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("MarkdownRenderer failed to render", error, info);
  }

  render(): ReactNode {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

function buildComponents(citationContext?: MarkdownCitationContext): Components {
  return {
    a({ href, children }) {
      if (href?.startsWith(CITATION_HREF_PREFIX)) {
        const citation = citationContext?.citationsById.get(href.slice(CITATION_HREF_PREFIX.length));
        if (!citation) return <span>{children}</span>;
        const enabled = citationContext?.canOpen(citation) ?? false;
        return (
          <button
            type="button"
            className="citation-chip"
            title={`${citation.title} — ${citation.detail}`}
            onClick={() => enabled && citationContext?.onOpen(citation)}
            disabled={!enabled}
          >
            {citation.kind === "task" ? citation.title : citation.citation_id}
          </button>
        );
      }
      if (!href) return <span>{children}</span>;
      const external = /^(https?:)?\/\//i.test(href);
      return (
        <a
          href={href}
          {...(external ? { target: "_blank", rel: "noopener noreferrer nofollow" } : {})}
        >
          {children}
        </a>
      );
    },
    table({ children }) {
      return (
        <div className="markdown-table-wrap">
          <table>{children}</table>
        </div>
      );
    },
    img({ alt }) {
      // Never load a remote image: record-derived text could otherwise be a
      // tracking beacon or attacker-controlled content in a trusted surface.
      return (
        <span className="markdown-image-placeholder">
          {alt?.trim() ? `[image: ${alt.trim()}]` : "[image omitted]"}
        </span>
      );
    },
  };
}

export function MarkdownRenderer({ content, citationContext, className }: MarkdownRendererProps) {
  const citationsById = citationContext?.citationsById;
  const remarkPlugins = useMemo<RemarkPlugins>(() => {
    const plugins: RemarkPlugins = [remarkGfm];
    if (citationsById && citationsById.size > 0) {
      plugins.push(createCitationPlugin(citationsById) as RemarkPlugins[number]);
    }
    return plugins;
  }, [citationsById]);
  const rehypePlugins = useMemo<RehypePlugins>(
    // v7 reports unknown languages without throwing; only highlight tagged code.
    () => [[rehypeHighlight, { detect: false }]],
    [],
  );
  const components = useMemo(() => buildComponents(citationContext), [citationContext]);

  const wrapperClass = `markdown-body${className ? ` ${className}` : ""}`;
  if (!content || !content.trim()) {
    return <div className={wrapperClass} />;
  }

  return (
    <div className={wrapperClass}>
      <MarkdownErrorBoundary fallback={<p className="answer-unavailable">{content}</p>}>
        <Markdown
          remarkPlugins={remarkPlugins}
          rehypePlugins={rehypePlugins}
          urlTransform={safeUrlTransform}
          skipHtml
          components={components}
        >
          {content}
        </Markdown>
      </MarkdownErrorBoundary>
    </div>
  );
}
