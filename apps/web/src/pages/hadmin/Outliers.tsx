import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, post } from "@/lib/api";
import { CHART, label, num, pct, time } from "@/lib/format";
import { Badge, Button, Card, Empty, ErrorState, Loading, PageHeader, Table } from "@/components/ui";
import type { StudySummary } from "@/lib/types";

interface Outliers {
  disagreements: { study_id: string; accession: string; label: string; verdict: string; ai_probability: number; doctor: string; note: string; ts: string }[];
  fp_fn: Record<string, { fp: number; fn: number; tp: number }>;
  uncertain: StudySummary[];
  quality: StudySummary[];
  label_errors: null | { scanned: number; suspects: { image: string; label: string; given: number; model_probability: number }[]; note: string; ts: string };
}

export default function HOutliers() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["outliers"], queryFn: () => api<Outliers>("/api/admin/outliers"), refetchInterval: 15000 });
  const scan = useMutation({
    mutationFn: () => post("/api/jobs", { kind: "label_errors" }),
    onSuccess: () => setTimeout(() => qc.invalidateQueries({ queryKey: ["outliers"] }), 6000),
  });
  const drift = useMutation({ mutationFn: () => post("/api/admin/simulate-drift?n=15") });
  if (q.isLoading) return <div className="p-6"><Loading /></div>;
  if (q.isError) return <div className="p-6"><ErrorState error={q.error} onRetry={() => q.refetch()} /></div>;
  const d = q.data!;
  const fpfn = Object.entries(d.fp_fn).filter(([, v]) => v.fp + v.fn + v.tp > 0).map(([k, v]) => ({ finding: label(k), ...v }));
  return (
    <div className="space-y-5 p-6">
      <PageHeader
        title="Outliers and false positives"
        subtitle="Cases to review locally. Built from doctors' corrections on this hospital's server."
        actions={<Button onClick={() => drift.mutate()} loading={drift.isPending} title="Adds 15 studies from a simulated new scanner">Demo: simulate scanner drift</Button>}
      />
      {drift.isSuccess && <p className="text-muted">Added 15 studies with a different scanner profile; drift scores update after they are analysed.</p>}
      <div className="grid gap-5 xl:grid-cols-2">
        <Card title="False positives / negatives by finding (doctor feedback)">
          {fpfn.length === 0 ? <Empty title="No doctor feedback yet" /> : (
            <div className="h-72">
              <ResponsiveContainer>
                <BarChart data={fpfn}>
                  <CartesianGrid stroke="#E4E0D8" />
                  <XAxis dataKey="finding" tick={{ fontSize: 11 }} interval={0} angle={-20} textAnchor="end" height={60} />
                  <YAxis allowDecimals={false} />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="tp" name="Confirmed" fill={CHART[0]} />
                  <Bar dataKey="fp" name="False positive" fill={CHART[2]} />
                  <Bar dataKey="fn" name="Missed (false negative)" fill={CHART[1]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>
        <Card title="Model disagreed with the doctor">
          <Table head={["Study", "Finding", "Verdict", "AI prob.", "Doctor", "When"]} empty={d.disagreements.length === 0}>
            {d.disagreements.slice(0, 30).map((x, i) => (
              <tr key={i}>
                <td className="num px-3 py-2">{x.accession}</td>
                <td className="px-3 py-2">{label(x.label)}</td>
                <td className="px-3 py-2"><Badge tone={x.verdict === "added" ? "warning" : "critical"}>{x.verdict === "added" ? "missed by AI" : "AI wrong"}</Badge></td>
                <td className="num px-3 py-2">{pct(x.ai_probability)}</td>
                <td className="px-3 py-2">{x.doctor}</td>
                <td className="px-3 py-2 text-muted">{time(x.ts)}</td>
              </tr>
            ))}
          </Table>
        </Card>
        <Card title="High-uncertainty cases (needs radiologist review)">
          <Table head={["Study", "Top finding", "Status"]} empty={d.uncertain.length === 0}>
            {d.uncertain.slice(0, 30).map((s) => (
              <tr key={s.id}><td className="num px-3 py-2">{s.accession}</td><td className="px-3 py-2">{label(s.top_finding) || "—"} {s.top_finding && <span className="num text-muted">{pct(s.top_probability)}</span>}</td><td className="px-3 py-2">{s.status}</td></tr>
            ))}
          </Table>
        </Card>
        <Card title="Image-quality outliers">
          <Table head={["Study", "Issue"]} empty={d.quality.length === 0}>
            {d.quality.slice(0, 30).map((s) => (
              <tr key={s.id}><td className="num px-3 py-2">{s.accession}</td><td className="px-3 py-2">{[s.quality_issues, s.ood ? "out-of-distribution" : ""].filter(Boolean).join("; ")}</td></tr>
            ))}
          </Table>
        </Card>
      </div>
      <Card title="Suspected label errors in local training data" actions={<Button onClick={() => scan.mutate()} loading={scan.isPending}>Scan now</Button>}>
        {!d.label_errors ? (
          <Empty title="No scan yet">Finds training labels the current model strongly disputes (confident-learning style). Candidates for re-review only.</Empty>
        ) : (
          <>
            <p className="mb-2 text-muted">{d.label_errors.note} Scanned {d.label_errors.scanned} images.</p>
            <Table head={["Image", "Finding", "Given label", "Model probability"]} empty={d.label_errors.suspects.length === 0}>
              {d.label_errors.suspects.map((s, i) => (
                <tr key={i}><td className="num px-3 py-2">{s.image}</td><td className="px-3 py-2">{label(s.label)}</td><td className="px-3 py-2">{s.given ? "present" : "absent"}</td><td className="num px-3 py-2">{num(s.model_probability, 2)}</td></tr>
              ))}
            </Table>
          </>
        )}
        {scan.isError && <ErrorState error={scan.error} />}
      </Card>
    </div>
  );
}
