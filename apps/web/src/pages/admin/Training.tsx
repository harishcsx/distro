import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pause, Play, Square, Swords } from "lucide-react";
import { useState } from "react";
import { api, post } from "@/lib/api";
import { num, time } from "@/lib/format";
import type { RoundRow, Session } from "@/lib/adminTypes";
import { useAggregatorEvents } from "@/lib/events";
import { Badge, Button, Card, ErrorState, Field, Loading, PageHeader, Table, Toggle, inputCls } from "@/components/ui";

const STRATS = [
  ["fedavg", "FedAvg (baseline)"], ["fedprox", "FedProx (non-IID)"], ["fedbn", "FedBN (local BatchNorm)"],
  ["median", "Coordinate-wise median"], ["trimmed_mean", "Trimmed mean"], ["krum", "Krum"], ["multikrum", "Multi-Krum"],
];
export const DEFAULT_CFG = {
  strategy: "fedavg", rounds: 3, local_epochs: 1, max_steps: 10, lr: 0.0001, batch_size: 16, fraction_fit: 1, min_clients: 4,
  mu: 0.01, trim_beta: 0.2, krum_f: 1, dp_enabled: false, dp_noise_multiplier: 1.0, dp_clip: 1.0, dp_budget: 10,
  attack_target: "", attack_type: "", auto_quarantine: false,
};

export default function Training() {
  const qc = useQueryClient();
  const [cfg, setCfg] = useState(DEFAULT_CFG);
  const st = useQuery({ queryKey: ["training-status"], queryFn: () => api<{ active: boolean; paused: boolean; session: Session | null }>("/api/training/status"), refetchInterval: 3000 });
  const sessions = useQuery({ queryKey: ["sessions"], queryFn: () => api<Session[]>("/api/training/sessions") });
  const sid = st.data?.session?.id;
  const rounds = useQuery({ queryKey: ["rounds", sid], queryFn: () => api<RoundRow[]>(`/api/training/rounds?session_id=${sid}`), enabled: !!sid, refetchInterval: 5000 });
  useAggregatorEvents((e) => {
    if (e.type.startsWith("round") || e.type === "status") {
      qc.invalidateQueries({ queryKey: ["training-status"] });
      qc.invalidateQueries({ queryKey: ["rounds"] });
    }
  });
  const start = useMutation({ mutationFn: () => post("/api/training/start", cfg), onSuccess: () => { qc.invalidateQueries({ queryKey: ["training-status"] }); qc.invalidateQueries({ queryKey: ["sessions"] }); } });
  const act = useMutation({ mutationFn: (a: string) => post(`/api/training/${a}`), onSuccess: () => qc.invalidateQueries({ queryKey: ["training-status"] }) });
  const set = (k: keyof typeof cfg, v: unknown) => setCfg({ ...cfg, [k]: v });
  const n = (k: keyof typeof cfg, label: string, step = 1, hint?: string) => (
    <Field label={label} hint={hint}><input type="number" step={step} className={inputCls} value={cfg[k] as number} onChange={(e) => set(k, +e.target.value)} /></Field>
  );
  const s = st.data?.session;
  return (
    <div className="space-y-5 p-6">
      <PageHeader title="Training control" subtitle="Start, pause or stop federated rounds. Nodes join from their own side when approved by their hospital." />
      {st.isError && <ErrorState error={st.error} onRetry={() => st.refetch()} />}
      <Card
        title="Current session"
        actions={
          st.data?.active && (
            <>
              {st.data.paused ? <Button onClick={() => act.mutate("resume")}><Play className="h-4 w-4" />Resume</Button> : <Button onClick={() => act.mutate("pause")}><Pause className="h-4 w-4" />Pause</Button>}
              <Button variant="danger" onClick={() => act.mutate("stop")}><Square className="h-4 w-4" />Stop</Button>
            </>
          )
        }
      >
        {st.isLoading ? <Loading /> : !s ? <p className="text-muted">No session has run yet.</p> : (
          <div className="flex flex-wrap items-center gap-3">
            <Badge tone={s.status === "running" ? "primary" : s.status === "done" ? "normal" : s.status === "failed" ? "critical" : "warning"}>{s.status}</Badge>
            <span>Session <span className="num">{s.id}</span> · round <span className="num">{s.current_round}</span> of <span className="num">{String(s.config.rounds)}</span> · {String(s.config.strategy)} · started by {s.started_by} {time(s.created_at)}</span>
            {s.config.attack_target ? <Badge tone="critical"><Swords className="h-3.5 w-3.5" />attack simulated on {String(s.config.attack_target)}</Badge> : null}
            {s.error && <span className="text-critical">{s.error}</span>}
          </div>
        )}
      </Card>
      <Card title="New session">
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); start.mutate(); }}>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Field label="Strategy"><select className={inputCls} value={cfg.strategy} onChange={(e) => set("strategy", e.target.value)}>{STRATS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
            {n("rounds", "Rounds")}
            {n("local_epochs", "Local epochs")}
            {n("max_steps", "Max steps / round", 1, "0 = full epochs")}
            {n("lr", "Learning rate", 0.00001)}
            {n("batch_size", "Batch size")}
            {n("min_clients", "Min clients")}
            {n("fraction_fit", "Client fraction", 0.05)}
            {cfg.strategy === "fedprox" && n("mu", "FedProx μ", 0.001)}
            {cfg.strategy === "trimmed_mean" && n("trim_beta", "Trim fraction β", 0.05)}
            {(cfg.strategy === "krum" || cfg.strategy === "multikrum") && n("krum_f", "Assumed byzantine f")}
          </div>
          <fieldset className="rounded-md border border-border p-3">
            <legend className="px-1 font-medium">Differential privacy</legend>
            <Toggle checked={cfg.dp_enabled} onChange={(v) => set("dp_enabled", v)} label="Clip + Gaussian noise on every site's update" />
            {cfg.dp_enabled && (
              <div className="mt-2 grid grid-cols-3 gap-3">
                {n("dp_noise_multiplier", "Noise multiplier σ", 0.1)}{n("dp_clip", "Clip norm C", 0.1)}{n("dp_budget", "ε budget per node", 0.5)}
                <p className="col-span-3 text-sm text-warning-ink">With only 4 sites, noise strong enough for a small ε dominates the update and the model will not learn. See docs/PRIVACY.md.</p>
              </div>
            )}
          </fieldset>
          <fieldset className="rounded-md border border-critical p-3">
            <legend className="px-1 font-medium text-critical">Simulate attack (demo only)</legend>
            <div className="grid grid-cols-3 gap-3">
              <Field label="Poisoned node"><select className={inputCls} value={cfg.attack_target} onChange={(e) => set("attack_target", e.target.value)}><option value="">None</option><option>hospital-a</option><option>hospital-b</option><option>hospital-c</option></select></Field>
              <Field label="Attack"><select className={inputCls} value={cfg.attack_type} onChange={(e) => set("attack_type", e.target.value)}><option value="">—</option><option value="label_flip">Label flipping (boosted)</option><option value="noise">Noise injection</option></select></Field>
              <div className="pt-6"><Toggle checked={cfg.auto_quarantine} onChange={(v) => set("auto_quarantine", v)} label="Auto-quarantine flagged nodes" /></div>
            </div>
          </fieldset>
          {start.isError && <ErrorState error={start.error} />}
          <Button variant="primary" size="lg" type="submit" loading={start.isPending} disabled={st.data?.active}><Play className="h-4 w-4" />Start session</Button>
        </form>
      </Card>
      <Card title={`Per-node results${sid ? ` (session ${sid})` : ""}`}>
        <Table head={["Round", "Node", "Examples", "Train loss", "Local val AUROC", "Update norm", "Anomaly", "Used"]} empty={!rounds.data?.length}>
          {(rounds.data ?? []).map((r, i) => (
            <tr key={i}>
              <td className="num px-3 py-2">{r.round}</td>
              <td className="px-3 py-2">{r.node_id}</td>
              <td className="num px-3 py-2">{r.num_examples}</td>
              <td className="num px-3 py-2">{num(r.metrics.train_loss as number)}</td>
              <td className="num px-3 py-2">{num(r.eval.mean_auroc as number)}</td>
              <td className="num px-3 py-2">{num(r.anomaly.update_norm, 2)}</td>
              <td className="px-3 py-2">{r.flagged ? <Badge tone="critical">flagged</Badge> : <Badge tone="normal">ok</Badge>}</td>
              <td className="px-3 py-2">{r.used ? "yes" : <Badge tone="warning">excluded</Badge>}</td>
            </tr>
          ))}
        </Table>
      </Card>
      <Card title="Past sessions">
        <Table head={["Id", "Status", "Strategy", "Rounds", "Started", "By"]} empty={!sessions.data?.length}>
          {(sessions.data ?? []).map((x) => (
            <tr key={x.id}><td className="num px-3 py-2">{x.id}</td><td className="px-3 py-2">{x.status}</td><td className="px-3 py-2">{String(x.config.strategy)}</td><td className="num px-3 py-2">{x.current_round}/{String(x.config.rounds)}</td><td className="px-3 py-2">{time(x.created_at)}</td><td className="px-3 py-2">{x.started_by}</td></tr>
          ))}
        </Table>
      </Card>
    </div>
  );
}
