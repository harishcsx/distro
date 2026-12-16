import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { api, post } from "@/lib/api";
import { bytes, num, time } from "@/lib/format";
import { Badge, Button, Card, Empty, ErrorState, Loading, PageHeader, Stat, Table, inputCls } from "@/components/ui";

interface Outbound {
  summary: { sent: number; blocked: number; bytes: number; by_kind: Record<string, number>; image_payloads: number; statement: string };
  rows: { ts: string; kind: string; destination: string; bytes: number; sha256: string; round: number | null; status: string; note: string }[];
}
interface Privacy {
  enabled: boolean; sigma: number | null; rounds_released: number; eps_spent: number; eps_budget: number | null; mechanism: string;
  mia: null | { attack_auc: number | null; verdict: string; members: number; non_members: number; explanation: string; model: string; ts: string };
}

export function EpsilonMeter({ spent, budget }: { spent: number; budget: number | null }) {
  const frac = budget ? Math.min(1, spent / budget) : 0;
  const tone = frac > 0.9 ? "bg-critical" : frac > 0.7 ? "bg-warning" : "bg-primary";
  return (
    <div>
      <div className="mb-1 flex justify-between text-sm">
        <span>ε spent <span className="num">{num(spent, 2)}</span></span>
        <span className="text-muted">budget <span className="num">{budget ?? "—"}</span></span>
      </div>
      <div className="h-3 rounded bg-surface-2" role="meter" aria-valuenow={spent} aria-valuemax={budget ?? undefined} aria-label="Privacy budget used">
        <div className={`h-full rounded ${tone}`} style={{ width: `${frac * 100}%` }} />
      </div>
    </div>
  );
}

export default function HPrivacy() {
  const qc = useQueryClient();
  const out = useQuery({ queryKey: ["outbound"], queryFn: () => api<Outbound>("/api/admin/outbound"), refetchInterval: 10000 });
  const pr = useQuery({ queryKey: ["privacy"], queryFn: () => api<Privacy>("/api/admin/privacy"), refetchInterval: 10000 });
  const [range, setRange] = useState({ from: "", to: "" });
  const mia = useMutation({
    mutationFn: () => post<{ job_id: number }>("/api/jobs", { kind: "mia" }),
    onSuccess: () => setTimeout(() => qc.invalidateQueries({ queryKey: ["privacy"] }), 4000),
  });
  const pdf = useMutation({
    mutationFn: async () => {
      const qs = new URLSearchParams();
      if (range.from) qs.set("from_round", range.from);
      if (range.to) qs.set("to_round", range.to);
      const b = await api<Blob>(`/api/admin/privacy/report.pdf?${qs}`);
      const url = URL.createObjectURL(b);
      const a = document.createElement("a");
      a.href = url;
      a.download = "radiofed-privacy-report.pdf";
      a.click();
      URL.revokeObjectURL(url);
    },
  });
  return (
    <div className="space-y-5 p-6">
      <PageHeader
        title="Privacy verification"
        subtitle="Evidence that patient data stays in this hospital."
        actions={
          <div className="flex items-end gap-2">
            <input className={`${inputCls} w-28`} placeholder="From round" value={range.from} onChange={(e) => setRange({ ...range, from: e.target.value })} aria-label="From round" />
            <input className={`${inputCls} w-28`} placeholder="To round" value={range.to} onChange={(e) => setRange({ ...range, to: e.target.value })} aria-label="To round" />
            <Button variant="primary" onClick={() => pdf.mutate()} loading={pdf.isPending}><Download className="h-4 w-4" />Compliance report (PDF)</Button>
          </div>
        }
      />
      {pdf.isError && <ErrorState error={pdf.error} />}
      {out.isLoading && <Loading />}
      {out.isError && <ErrorState error={out.error} onRetry={() => out.refetch()} />}
      {out.data && (
        <>
          <div className={`flex items-start gap-3 rounded-lg border p-4 ${out.data.summary.image_payloads === 0 ? "border-normal bg-normal-soft" : "border-critical bg-critical-soft"}`}>
            <ShieldCheck className="mt-0.5 h-6 w-6 text-normal-ink" aria-hidden />
            <div>
              <div className="font-semibold">{out.data.summary.image_payloads === 0 ? "Zero image, DICOM or patient-identifier payloads have left this hospital." : "Unexpected payloads detected"}</div>
              <div className="text-muted">{out.data.summary.statement} Every payload passes an allow-list guard; anything else is blocked and logged.</div>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Payloads sent" value={out.data.summary.sent} />
            <Stat label="Model updates" value={out.data.summary.by_kind.model_update ?? 0} />
            <Stat label="Data volume" value={bytes(out.data.summary.bytes)} />
            <Stat label="Blocked by guard" value={out.data.summary.blocked} tone={out.data.summary.blocked ? "warning" : undefined} />
          </div>
        </>
      )}
      <div className="grid gap-5 xl:grid-cols-2">
        <Card title="Differential privacy budget">
          {pr.isLoading && <Loading />}
          {pr.data && (pr.data.enabled ? (
            <div className="space-y-3">
              <EpsilonMeter spent={pr.data.eps_spent} budget={pr.data.eps_budget} />
              <p className="text-muted">{pr.data.mechanism}. Noise multiplier <span className="num">{pr.data.sigma}</span>, rounds released <span className="num">{pr.data.rounds_released}</span>, δ = 1e-5. Training stops automatically before ε would pass the budget.</p>
            </div>
          ) : (
            <Empty title="DP noise not enabled for this hospital's rounds">
              No formal ε guarantee applies yet; only model updates left the site. The network operator can enable DP per training session.
            </Empty>
          ))}
        </Card>
        <Card title="Membership-inference test" actions={<Button onClick={() => mia.mutate()} loading={mia.isPending}>Run test now</Button>}>
          {pr.data?.mia?.attack_auc != null ? (
            <div className="space-y-2">
              <div className="flex items-center gap-3">
                <span className="num text-[28px] font-semibold">{num(pr.data.mia.attack_auc, 3)}</span>
                <Badge tone={pr.data.mia.attack_auc < 0.6 ? "normal" : pr.data.mia.attack_auc < 0.7 ? "warning" : "critical"}>{pr.data.mia.verdict}</Badge>
              </div>
              <p className="text-muted">{pr.data.mia.explanation}</p>
              <p className="text-sm text-muted">Tested {pr.data.mia.model}, {pr.data.mia.members} members vs {pr.data.mia.non_members} non-members, {time(pr.data.mia.ts)}.</p>
            </div>
          ) : (
            <Empty title="Not run yet">Runs on this hospital's server against the local model. Lower attack AUC means better privacy.</Empty>
          )}
          {mia.isSuccess && <p className="mt-2 text-sm text-muted">Test started; the result appears here in under a minute.</p>}
          {mia.isError && <ErrorState error={mia.error} />}
        </Card>
      </div>
      <Card title="Outbound traffic log">
        {out.data && (
          <Table head={["Time", "Type", "Round", "Size", "SHA-256", "Destination", "Status"]} empty={out.data.rows.length === 0}>
            {out.data.rows.map((r, i) => (
              <tr key={i}>
                <td className="whitespace-nowrap px-3 py-2">{time(r.ts)}</td>
                <td className="px-3 py-2">{r.kind.replace("_", " ")}</td>
                <td className="num px-3 py-2">{r.round ?? "—"}</td>
                <td className="num px-3 py-2">{bytes(r.bytes)}</td>
                <td className="num px-3 py-2 text-muted">{r.sha256.slice(0, 16)}</td>
                <td className="px-3 py-2 text-muted">{r.destination}</td>
                <td className="px-3 py-2"><Badge tone={r.status === "sent" ? "normal" : "critical"}>{r.status}</Badge>{r.note && <span className="ml-1 text-sm text-muted">{r.note}</span>}</td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </div>
  );
}
