import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { Flag, HelpCircle, ScanEye } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { ago, label, pct } from "@/lib/format";
import { URGENCY, type StudySummary } from "@/lib/types";
import { useHotkeys } from "@/lib/useHotkeys";
import { Badge, Empty, ErrorState, Kbd, Loading, PageHeader, Severity } from "@/components/ui";
import { ShortcutHelp } from "./ShortcutHelp";

const FILTERS = [
  { id: "unread", label: "Unread" },
  { id: "flagged", label: "Flagged" },
  { id: "mine", label: "Mine" },
  { id: "signed", label: "Signed" },
  { id: "all", label: "All" },
] as const;

export default function Worklist() {
  const [filter, setFilter] = useState<(typeof FILTERS)[number]["id"]>("unread");
  const [cursor, setCursor] = useState(0);
  const [help, setHelp] = useState(false);
  const nav = useNavigate();
  const q = useQuery({
    queryKey: ["studies", filter],
    queryFn: () => api<{ studies: StudySummary[]; model_version: string }>(`/api/studies?filter=${filter}`),
    refetchInterval: 8000,
  });
  const studies = useMemo(() => q.data?.studies ?? [], [q.data]);
  useEffect(() => {
    sessionStorage.setItem("radiofed-worklist", JSON.stringify(studies.map((s) => s.id)));
  }, [studies]);
  useEffect(() => setCursor(0), [filter]);

  const open = (s?: StudySummary, emergency = false) => s && nav(`/study/${s.id}${emergency ? "?mode=emergency" : ""}`);
  useHotkeys({
    j: () => setCursor((c) => Math.min(c + 1, studies.length - 1)),
    k: () => setCursor((c) => Math.max(c - 1, 0)),
    Enter: () => open(studies[cursor]),
    e: () => open(studies.find((s) => s.urgency === 3 && s.status !== "signed") ?? studies[cursor], true),
    "?": () => setHelp(true),
  });
  useEffect(() => {
    document.getElementById(`row-${cursor}`)?.scrollIntoView({ block: "nearest" });
  }, [cursor]);

  const critical = studies.filter((s) => s.urgency === 3 && s.status !== "signed").length;
  return (
    <div className="p-6">
      <PageHeader
        title="Worklist"
        subtitle={
          <>
            Sorted by AI urgency, then waiting time. <Kbd>J</Kbd>/<Kbd>K</Kbd> move, <Kbd>Enter</Kbd> open, <Kbd>E</Kbd> emergency mode on the top critical case.
          </>
        }
        actions={
          <button className="inline-flex min-h-[40px] items-center gap-2 rounded-md px-3 hover:bg-surface-2" onClick={() => setHelp(true)}>
            <HelpCircle className="h-4 w-4" aria-hidden /> Shortcuts <Kbd>?</Kbd>
          </button>
        }
      />
      <div className="mb-4 flex flex-wrap items-center gap-2" role="tablist" aria-label="Filter studies">
        {FILTERS.map((f) => (
          <button
            key={f.id}
            role="tab"
            aria-selected={filter === f.id}
            onClick={() => setFilter(f.id)}
            className={clsx(
              "min-h-[40px] rounded-md border px-4",
              filter === f.id ? "border-primary bg-primary-soft font-medium text-primary" : "border-border bg-surface hover:bg-surface-2",
            )}
          >
            {f.label}
          </button>
        ))}
        {critical > 0 && (
          <span className="ml-auto">
            <Severity level="critical" label={`${critical} critical waiting`} />
          </span>
        )}
      </div>
      {q.isLoading && <Loading what="Loading worklist" />}
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {q.isSuccess && studies.length === 0 && (
        <Empty title="No studies in this view">
          {filter === "unread" ? "All caught up. New studies appear here automatically, or upload one." : "Try another filter."}
        </Empty>
      )}
      {studies.length > 0 && (
        <div className="overflow-hidden rounded-lg border border-border bg-surface">
          <table className="w-full text-left">
            <thead className="border-b border-border text-sm text-muted">
              <tr>
                <th className="w-2 p-0" />
                <th className="px-4 py-3 font-medium">Urgency</th>
                <th className="px-4 py-3 font-medium">Study</th>
                <th className="px-4 py-3 font-medium">Top AI finding</th>
                <th className="px-4 py-3 font-medium">Flags</th>
                <th className="px-4 py-3 font-medium">Waiting</th>
                <th className="px-4 py-3 font-medium">Status</th>
              </tr>
            </thead>
            <tbody>
              {studies.map((s, i) => {
                const level = URGENCY[s.urgency] ?? "normal";
                return (
                  <tr
                    id={`row-${i}`}
                    key={s.id}
                    onClick={() => open(s)}
                    aria-selected={i === cursor}
                    className={clsx(
                      "cursor-pointer border-b border-border last:border-0",
                      i === cursor ? "bg-primary-soft" : "hover:bg-surface-2",
                      s.status === "signed" && "opacity-60",
                    )}
                  >
                    <td className={clsx("w-1.5 p-0", level === "critical" ? "bg-critical" : level === "urgent" ? "bg-warning" : "bg-transparent")} />
                    <td className="px-4 py-3">{s.analysed ? <Severity level={level} /> : <Badge>Analysing…</Badge>}</td>
                    <td className="px-4 py-3">
                      <Link to={`/study/${s.id}`} className="num font-medium text-text no-underline" onClick={(e) => e.stopPropagation()}>
                        {s.accession}
                      </Link>
                      <div className="text-sm text-muted">
                        {[s.sex, s.age != null ? `${s.age} y` : null, s.view, s.source === "upload" ? "uploaded" : null].filter(Boolean).join(" · ")}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-finding">
                      {s.top_finding ? (
                        <>
                          {label(s.top_finding)} <span className="num text-muted">{pct(s.top_probability)}</span>
                        </>
                      ) : s.analysed ? (
                        <span className="text-muted">None above threshold</span>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap gap-1">
                        {s.needs_review && <Badge tone="warning"><ScanEye className="h-3.5 w-3.5" aria-hidden />Needs review</Badge>}
                        {s.flagged && <Badge tone="critical"><Flag className="h-3.5 w-3.5" aria-hidden />Flagged</Badge>}
                        {(s.quality_issues || s.ood) && <Badge tone="warning">Image check</Badge>}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-muted">{ago(s.created_at)}</td>
                    <td className="px-4 py-3">
                      <Badge tone={s.status === "signed" ? "normal" : s.status === "in_progress" ? "primary" : "neutral"}>
                        {s.status === "in_progress" ? "In progress" : s.status === "signed" ? "Signed" : "Unread"}
                      </Badge>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      <ShortcutHelp open={help} onOpenChange={setHelp} />
    </div>
  );
}
