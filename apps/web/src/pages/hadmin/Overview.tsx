import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { PauseCircle, PlayCircle } from "lucide-react";
import { api, post } from "@/lib/api";
import { CHART, num } from "@/lib/format";
import { Badge, Button, Card, Empty, ErrorState, Loading, PageHeader, Stat, Table } from "@/components/ui";

interface Overview {
  display_name: string; approved: boolean; model_version: string; aggregator_online: boolean; training_now: boolean;
  rounds_participated: number; samples: { train_images: number; val_images: number; doctor_labels: number };
  compute_seconds: number; fit_history: Record<string, number | string>[]; eval_history: Record<string, number | string>[];
  versions: { id: string; status: string; strategy: string; global_mean_auroc: number | null; local_mean_auroc: number | null; global_test: number | null }[] | null;
}

export default function HOverview() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["hadmin-overview"], queryFn: () => api<Overview>("/api/admin/overview"), refetchInterval: 10000 });
  const fb = useQuery({ queryKey: ["feedback-impact"], queryFn: () => api<{ series: { session_id: number; round: number; local_val_auroc: number; corrections_used: number }[]; corrections: number; signed_reports: number }>("/api/admin/feedback-impact") });
  const part = useMutation({
    mutationFn: (approved: boolean) => post("/api/admin/participation", { approved, reason: approved ? "approved" : "held by hospital admin" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["hadmin-overview"] }),
  });
  if (q.isLoading) return <div className="p-6"><Loading /></div>;
  if (q.isError) return <div className="p-6"><ErrorState error={q.error} onRetry={() => q.refetch()} /></div>;
  const d = q.data!;
  const chart = (d.versions ?? []).filter((v) => v.global_mean_auroc != null).map((v) => ({ version: v.id, global: v.global_mean_auroc, local: v.local_mean_auroc }));
  const fbSeries = (fb.data?.series ?? []).map((s) => ({ ...s, x: `s${s.session_id}-r${s.round}` }));
  return (
    <div className="space-y-5 p-6">
      <PageHeader
        title={`Local training: ${d.display_name}`}
        subtitle="Only model updates leave this hospital. Counts below never include images."
        actions={
          <>
            <Badge tone={d.aggregator_online ? "normal" : "critical"}>{d.aggregator_online ? "Aggregator reachable" : "Aggregator offline"}</Badge>
            {d.training_now && <Badge tone="primary">Training round in progress</Badge>}
          </>
        }
      />
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Stat label="Rounds participated" value={d.rounds_participated} />
        <Stat label="Training images (count)" value={d.samples.train_images} />
        <Stat label="Doctor-confirmed labels" value={d.samples.doctor_labels} hint="used next round" />
        <Stat label="Compute used" value={`${Math.round(d.compute_seconds)} s`} />
        <Stat label="Model in use" value={<span className="text-[18px]">{d.model_version}</span>} />
      </div>
      <Card
        title="Participation in the next round"
        actions={
          d.approved ? (
            <Button variant="secondary" onClick={() => part.mutate(false)} loading={part.isPending}><PauseCircle className="h-4 w-4" />Hold participation</Button>
          ) : (
            <Button variant="primary" onClick={() => part.mutate(true)} loading={part.isPending}><PlayCircle className="h-4 w-4" />Approve participation</Button>
          )
        }
      >
        {d.approved ? (
          <p><Badge tone="normal">Approved</Badge> This hospital will train in the next federated round when the network operator starts one.</p>
        ) : (
          <p><Badge tone="warning">On hold</Badge> This hospital will not train or send updates until you approve again. Inference keeps working.</p>
        )}
        {part.isError && <ErrorState error={part.error} />}
      </Card>
      <div className="grid gap-5 xl:grid-cols-2">
        <Card title="Local vs global performance (mean AUROC per model version)">
          {chart.length === 0 ? (
            <Empty title="No evaluated rounds yet">Metrics appear after the first federated round finishes.</Empty>
          ) : (
            <div className="h-72">
              <ResponsiveContainer>
                <LineChart data={chart}>
                  <CartesianGrid stroke="#E4E0D8" />
                  <XAxis dataKey="version" tick={{ fontSize: 12 }} />
                  <YAxis domain={[0.4, 1]} tick={{ fontSize: 12 }} />
                  <Tooltip />
                  <Legend />
                  <Line dataKey="global" name="Global (all sites)" stroke={CHART[0]} strokeWidth={2} dot />
                  <Line dataKey="local" name="This hospital (local val)" stroke={CHART[1]} strokeWidth={2} dot />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>
        <Card title="Doctor feedback impact">
          {fbSeries.length === 0 ? (
            <Empty title="No rounds with local evaluation yet" />
          ) : (
            <>
              <p className="mb-2 text-muted">
                {fb.data?.corrections ?? 0} corrections and {fb.data?.signed_reports ?? 0} signed reports so far. Rounds marked with corrections used them as training labels.
              </p>
              <div className="h-60">
                <ResponsiveContainer>
                  <LineChart data={fbSeries}>
                    <CartesianGrid stroke="#E4E0D8" />
                    <XAxis dataKey="x" tick={{ fontSize: 12 }} />
                    <YAxis domain={[0.4, 1]} tick={{ fontSize: 12 }} />
                    <Tooltip />
                    <Line dataKey="local_val_auroc" name="Local val AUROC" stroke={CHART[0]} strokeWidth={2} />
                    <Line dataKey="corrections_used" name="Corrections used" stroke={CHART[2]} yAxisId={0} hide />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </>
          )}
        </Card>
      </div>
      <Card title="Round history (this hospital)">
        <Table head={["Session", "Round", "Train loss", "Steps", "Samples", "Seconds", "Corrections used", "Status"]} empty={d.fit_history.length === 0}>
          {[...d.fit_history].reverse().map((f, i) => (
            <tr key={i}>
              <td className="num px-3 py-2">{f.session_id ?? "—"}</td>
              <td className="num px-3 py-2">{f.round}</td>
              <td className="num px-3 py-2">{num(f.train_loss as number)}</td>
              <td className="num px-3 py-2">{f.steps ?? "—"}</td>
              <td className="num px-3 py-2">{f.samples ?? 0}</td>
              <td className="num px-3 py-2">{num(f.seconds as number, 1)}</td>
              <td className="num px-3 py-2">{f.corrections_used ?? 0}</td>
              <td className="px-3 py-2">{f.skipped ? <Badge tone="warning">{String(f.skipped).replace(/_/g, " ")}</Badge> : f.attack ? <Badge tone="critical">simulated attack</Badge> : <Badge tone="normal">sent</Badge>}</td>
            </tr>
          ))}
        </Table>
      </Card>
    </div>
  );
}
