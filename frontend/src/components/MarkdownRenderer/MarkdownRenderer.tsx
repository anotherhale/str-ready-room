import { useMemo } from "react";
import Markdown, { type Components, type Options } from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import remarkGfm from "remark-gfm";

import type { JevCitation } from "../../types";

/**
 * Renders model-authored Markdown as safe, structured content.
 *
 * Raw HTML is dropped (`skipHtml`), URLs are restricted to http(s)/mailto/tel
 * and relative targets, and citation tokens are only turned into interactive
 * chips when the id is present in the server-validated citation set.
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
    // Citation tokens inside code are literal; never linkify them.
    if (child.type !== "code" && child.type !== "inlineCode") {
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
  if (!scheme) return trimmed; // relative path, anchor, or protocol-relative
  const protocol = scheme[1].toLowerCase();
  if (protocol === "http" || protocol === "https" || protocol === "mailto" || protocol === "tel") {
    return trimmed;
  }
  return "";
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
    () => [[rehypeHighlight, { detect: false, ignoreMissing: true }]],
    [],
  );
  const components = useMemo(() => buildComponents(citationContext), [citationContext]);

  const wrapperClass = `markdown-body${className ? ` ${className}` : ""}`;
  if (!content || !content.trim()) {
    return <div className={wrapperClass} />;
  }

  return (
    <div className={wrapperClass}>
      <Markdown
        remarkPlugins={remarkPlugins}
        rehypePlugins={rehypePlugins}
        urlTransform={safeUrlTransform}
        skipHtml
        components={components}
      >
        {content}
      </Markdown>
    </div>
  );
}
