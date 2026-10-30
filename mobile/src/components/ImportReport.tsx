// The outcome of a project import (Excel template or connector run): totals plus a row-by-row table.
import type { ProjectImportOut } from "../lib/api";

export default function ImportReport({ result }: { result: ProjectImportOut }) {
  const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;
  const tasks = result.target === "tasks";
  const updated = result.updated ?? 0;
  return (
    <div className="space-y-2">
      <p className="text-sm">
        <span className="font-semibold text-success">{result.created} created</span>
        {updated > 0 && <span className="font-semibold text-primary"> · {updated} updated</span>}
        {result.skipped > 0 && <span className="font-semibold text-ink-soft"> · {result.skipped} skipped</span>}
        {result.failed > 0 && <span className="font-semibold text-danger"> · {result.failed} failed</span>}
        {!tasks && <span className="text-ink-soft"> · {plural(result.bill_codes_added, "bill code")} attached</span>}
        {!tasks && result.bill_codes_created > 0 && <span className="text-ink-soft"> · {result.bill_codes_created} new bill code{result.bill_codes_created === 1 ? "" : "s"} created</span>}
      </p>
      {result.warnings.map((w, i) => (
        <p key={i} className="text-xs text-warning">{w}</p>
      ))}
      <div className="max-h-72 overflow-y-auto rounded-md border border-line">
        <table className="w-full text-xs">
          <thead className="sticky top-0 bg-paper text-ink-faint text-left">
            <tr>
              <th className="px-3 py-2 font-medium w-12">Row</th>
              <th className="px-3 py-2 font-medium">{tasks ? "Project › Task" : "Project"}</th>
              <th className="px-3 py-2 font-medium">Result</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {result.results.map((r, i) => (
              <tr key={`${r.row}-${i}`} className="align-top">
                <td className="px-3 py-2 text-ink-faint">{r.row}</td>
                <td className="px-3 py-2 text-ink">{r.name || "—"}</td>
                <td className="px-3 py-2">
                  {r.status === "created" || r.status === "updated" ? (
                    <>
                      <span className={r.status === "created" ? "text-success" : "text-primary"}>{r.status === "created" ? "Created" : "Updated"}</span>
                      {!tasks && <span className="text-ink-soft"> · {plural(r.bill_codes_added, "bill code")}{r.bill_codes_created > 0 ? ` (${r.bill_codes_created} new)` : ""}</span>}
                      {r.warnings.map((w, j) => (
                        <p key={j} className="text-warning mt-0.5">{w}</p>
                      ))}
                    </>
                  ) : r.status === "skipped" ? (
                    <span className="text-ink-soft">Skipped · {r.error}</span>
                  ) : (
                    <span className="text-danger">{r.error}</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
