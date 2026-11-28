import DOMPurify from "dompurify";
import { marked } from "marked";
import { useMemo } from "react";

marked.setOptions({ gfm: true, breaks: false });

/** Renders staff-written Markdown, sanitized. Links open in a new tab. */
export function Markdown({ source }: { source: string }) {
  const html = useMemo(() => {
    const raw = marked.parse(source || "", { async: false }) as string;
    const clean = DOMPurify.sanitize(raw, { USE_PROFILES: { html: true } });
    return clean.replace(/<a /g, '<a target="_blank" rel="noreferrer noopener" ');
  }, [source]);
  return <div className="prose" dangerouslySetInnerHTML={{ __html: html }} />;
}
