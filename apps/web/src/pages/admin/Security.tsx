import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ShieldAlert, ShieldCheck } from "lucide-react";
import { api, post } from "@/lib/api";
import { CHART, num } from "@/lib/format";
import type { NodeRow, RoundRow, Session } from "@/lib/adminTypes";
import { Badge, Button, Card, Empty, ErrorState, Loading, PageHeader, Table } from "@/components/ui";

export default function Security() {
  const qc = useQueryClient();
  const nodes = useQuery({ queryKey: ["nodes"], queryFn: () => api<NodeRow[]>("/api/nodes"), refetchInterval: 5000 });
  const st = useQuery({ queryKey: ["training-status"], queryFn: () => api<{ session: Session | null }>("/api/training/status"), refetchInterval: 5000 });
  const sid = st.data?.session?.id;
  const rounds = useQuery({ queryKey: ["rounds", sid], queryFn: () => api<RoundRow[]>(`/api/training/rounds?session_id=${sid}`), enabled: !!sid, refetchInterval: 5000 });
  const reg = useQuery({ queryKey: ["registry"], queryFn: () => api<{ id: string; session_id: number | null; round: number; metrics: { mean_auroc?: number | null } }[]>("/api/registry") });
  const quarantine = useMutation({
    mutationFn: ({ id, on }: { id: string; on: boolean }) => post(`/api/nodes/${id}/${on ? "quarantine" : "release"}`, on ? { reason: "Anomalous updates (rogue-node detection)" } : undefined),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["nodes"] }),
  });
  const rows = rounds.data ?? [];
  const nodeIds = [...new Set(rows.map((r) => r.node_id))];
  const byRound = [...new Set(rows.map((r) => r.round))].sort((a, b) => a - b).map((round) => {
    const o: Record<string, number | null> = { round };
    for (const r of rows.filter((x) => x.round === round)) o[r.node_id] = r.anomaly.anomaly_score ?? null;
    const v = (reg.data ?? []).find((m) => m.session_id === sid && m.round === round);
    o.global = v?.metrics.mean_auroc ?? null;
    return o;
  });
  const flaggedNodes = new Set(rows.filter((r) => r.flagged).map((r) => r.node_id));
  return (
    <div className="space-y-5 p-6">
      <PageHeader title="Rogue node / poisoning detection" subtitle="Each round, every site's update is scored: norm outliers, direction vs the median update, distance from the robust aggregate. Flag → review → quarantine." />
      {(nodes.isError || rounds.isError) && <ErrorState error={nodes.error ?? rounds.error} />}
      <Card title="Nodes">
        {nodes.isLoading ? <Loading /> : (
          <Table head={["Node", "Status", "Latest evidence", "Action"]}>
            {(nodes.data ?? []).filter((n) => n.kind === "hospital" || n.kind === "research").map((n) => {
              const last = [...rows].reverse().find((r) => r.node_id === n.id);
              return (
                <tr key={n.id}>
                  <td className="px-3 py-2 font-medium">{n.display_name}</td>
                  <td className="px-3 py-2">
                    {n.quarantined ? <Badge tone="critical"><ShieldAlert className="h-3.5 w-3.5" />Quarantined</Badge>
                      : flaggedNodes.has(n.id) ? <Badge tone="warning"><ShieldAlert className="h-3.5 w-3.5" />Flagged</Badge>
                      : <Badge tone="normal"><ShieldCheck className="h-3.5 w-3.5" />Trusted</Badge>}
                  </td>
                  <td className="px-3 py-2 text-sm">
                    {last ? (
                      <>norm z <span className="num">{num(last.anomaly.norm_z, 1)}</span> · cos <span className="num">{num(last.anomaly.cosine_to_median, 2)}</span> · dist z <span className="num">{num(last.anomaly.distance_z, 1)}</span>
                        {last.anomaly.reasons?.length ? <div className="text-critical">{last.anomaly.reasons.join("; ")}</div> : null}</>
                    ) : <span className="text-muted">no rounds yet</span>}
                  </td>
                  <td className="px-3 py-2">
                    {n.quarantined ? <Button size="sm" onClick={() => quarantine.mutate({ id: n.id, on: false })}>Release</Button>
                      : <Button size="sm" variant={flaggedNodes.has(n.id) ? "danger" : "secondary"} onClick={() => quarantine.mutate({ id: n.id, on: true })}>Quarantine</Button>}
                  </td>
                </tr>
              );
            })}
          </Table>
        )}
        <p className="mt-3 text-sm text-muted">Quarantine excludes the node's updates from aggregation from the next round on. The node keeps training so evidence keeps accumulating; the action and its evidence are written to the audit log.</p>
      </Card>
      <Card title={`Anomaly score per round${sid ? ` (session ${sid})` : ""} and global AUROC`}>
        {byRound.length === 0 ? <Empty title="No rounds yet">Start a session (optionally with the attack switch) to see scores.</Empty> : (
          <div className="h-80">
            <ResponsiveContainer>
              <LineChart data={byRound}>
                <CartesianGrid stroke="#E4E0D8" />
                <XAxis dataKey="round" />
                <YAxis yAxisId="a" label={{ value: "anomaly score", angle: -90, position: "insideLeft" }} />
                <YAxis yAxisId="b" orientation="right" domain={[0.4, 1]} label={{ value: "global AUROC", angle: 90, position: "insideRight" }} />
                <Tooltip />
                <Legend />
                {nodeIds.map((id, i) => <Line key={id} yAxisId="a" dataKey={id} stroke={CHART[(i + 1) % CHART.length]} strokeWidth={2} />)}
                <Line yAxisId="b" dataKey="global" name="global AUROC" stroke={CHART[0]} strokeWidth={3} strokeDasharray="6 3" />
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
      </Card>
    </div>
  );
}
