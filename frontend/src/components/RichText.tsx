// Read-only display of a formatted Weekly Summary (cleaned before it is shown).
import { RICH_TEXT_CLASSES, toHtml } from "../lib/richText";

export default function RichText({ html, className = "" }: { html: string | null | undefined; className?: string }) {
  return <div className={`${RICH_TEXT_CLASSES} ${className}`} dangerouslySetInnerHTML={{ __html: toHtml(html) }} />;
}
