import { useQuery } from "@tanstack/react-query";
import { Background, BaseEdge, getStraightPath, ReactFlow, type Edge, type EdgeProps, type Node, Handle, Position } from "@xyflow/react";
import "@/styles/reactflow-base.css";
import clsx from "clsx";
import { Building2, FlaskConical, Server } from "lucide-react";
import { useMemo, useState } from "react";
import { api } from "@/lib/api";
import { bytes, num } from "@/lib/format";
import { useAggregatorEvents, type FLEvent } from "@/lib/events";
import type { NodeRow } from "@/lib/adminTypes";
import { Badge, Card, ErrorState, Loading, PageHeader, Stat } from "@/components/ui";

type Pulse = { id: number; node: string; dir: "send" | "receive"; bytes: number };

function NodeCard({ data }: { data: { row?: NodeRow; agg?: boolean; label: string; training: boolean } }) {
  const r = data.row;
  const Icon = data.agg ? Server : r?.kind === "research" ? FlaskConical : Building2;
  return (
    <div className={clsx("w-[210px] rounded-lg border-2 bg-surface p-3 text-text shadow-card", data.agg ? "border-primary" : r?.quarantined ? "border-critical" : r?.online ? "border-border" : "border-warmgrey border-dashed")}>
      <Handle type="target" position={Position.Top} className="!opacity-0" />
      <Handle type="source" position={Position.Bottom} className="!opacity-0" />
      <div className="flex items-center gap-2 font-semibold">
        <Icon className="h-5 w-5 text-primary" aria-hidden /> {data.label}
      </div>
      {data.agg ? (
        <div className="mt-1 text-sm text-muted">Aggregation + registry {data.training && <Badge tone="primary">training</Badge>}</div>
      ) : r ? (
        <div className="mt-1 space-y-1 text-sm">
          <div className="flex flex-wrap gap-1">
            <Badge tone={r.online ? "normal" : "neutral"}>{r.online ? "online" : "offline"}</Badge>
            {r.quarantined && <Badge tone="critical">quarantined</Badge>}
            {r.status.approved === false && <Badge tone="warning">on hold</Badge>}
          </div>
          <div className="text-muted">
            <span className="num">{r.status.dataset_count ?? "—"}</span> train images (count) · model <span className="num">{r.status.version ?? "—"}</span>
          </div>
          {r.eps_budget > 0 && <div className="text-muted">ε <span className="num">{num(r.eps_spent, 2)}</span> / {r.eps_budget}</div>}
        </div>
      ) : null}
    </div>
  );
}

function PulseEdge(props: EdgeProps & { data?: { pulses: Pulse[] } }) {
  const [path] = getStraightPath(props);
  const pulses = props.data?.pulses ?? [];
  return (
    <>
      <BaseEdge path={path} style={{ stroke: "#C9C3B8", strokeWidth: 2 }} />
      {pulses.map((p) => (
        <circle key={p.id} r={7} fill={p.dir === "send" ? "#1E5B45" : "#B7791F"}>
          <animateMotion dur="1.4s" repeatCount="1" fill="freeze" path={path} keyPoints={p.dir === "send" ? "0;1" : "1;0"} keyTimes="0;1" calcMode="linear" />
        </circle>
      ))}
    </>
  );
}

const POS: Record<string, { x: number; y: number }> = {
  aggregator: { x: 380, y: 20 },
  "hospital-a": { x: 0, y: 300 },
  "hospital-b": { x: 260, y: 300 },
  "hospital-c": { x: 520, y: 300 },
  "research-institute": { x: 780, y: 300 },
};

export default function NetworkMap() {
  const nodes = useQuery({ queryKey: ["nodes"], queryFn: () => api<NodeRow[]>("/api/nodes"), refetchInterval: 5000 });
  const status = useQuery({ queryKey: ["training-status"], queryFn: () => api<{ active: boolean; session: { id: number; current_round: number; config: { rounds: number } } | null }>("/api/training/status"), refetchInterval: 4000 });
  const [pulses, setPulses] = useState<Pulse[]>([]);
  const [log, setLog] = useState<FLEvent[]>([]);
  const [moved, setMoved] = useState(0);
  useAggregatorEvents((e) => {
    setLog((l) => [e, ...l].slice(0, 40));
    if (e.type === "transfer") {
      const p: Pulse = { id: e.seq, node: String(e.node_id), dir: e.direction as Pulse["dir"], bytes: Number(e.bytes) };
      setMoved((m) => m + p.bytes);
      setPulses((ps) => [...ps, p]);
      setTimeout(() => setPulses((ps) => ps.filter((x) => x.id !== p.id)), 1600);
    }
  });
  const rows = useMemo(() => nodes.data ?? [], [nodes.data]);
  const training = !!status.data?.active;
  const flowNodes: Node[] = useMemo(
    () => [
      { id: "aggregator", position: POS.aggregator, data: { agg: true, label: "Irynt aggregator", training }, type: "card", draggable: false },
      ...rows.filter((r) => r.active).map((r) => ({ id: r.id, position: POS[r.id] ?? { x: 0, y: 500 }, data: { row: r, label: r.display_name, training }, type: "card", draggable: false })),
    ],
    [rows, training],
  );
  const edges: Edge[] = useMemo(
    () => rows.filter((r) => r.active).map((r) => ({ id: `e-${r.id}`, source: "aggregator", target: r.id, type: "pulse", data: { pulses: pulses.filter((p) => p.node === r.id) } })),
    [rows, pulses],
  );
  return (
    <div className="space-y-5 p-6">
      <PageHeader
        title="Network map"
        subtitle="Live view of the federation. Moving dots are model weights: green = global model sent to a site, amber = model update returned. No images ever travel."
      />
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Nodes online" value={`${rows.filter((r) => r.online).length} / ${rows.filter((r) => r.active).length}`} />
        <Stat label="Training" value={training ? `Round ${status.data?.session?.current_round ?? 0} / ${status.data?.session?.config.rounds ?? "?"}` : "Idle"} />
        <Stat label="Quarantined" value={rows.filter((r) => r.quarantined).length} tone={rows.some((r) => r.quarantined) ? "critical" : undefined} />
        <Stat label="Weights moved (this view)" value={bytes(moved)} hint="model parameters only" />
      </div>
      {nodes.isLoading && <Loading />}
      {nodes.isError && <ErrorState error={nodes.error} onRetry={() => nodes.refetch()} />}
      <Card className="h-[520px] overflow-hidden" title="Topology">
        <div className="h-[450px]">
          <ReactFlow nodes={flowNodes} edges={edges} nodeTypes={{ card: NodeCard }} edgeTypes={{ pulse: PulseEdge }} fitView proOptions={{ hideAttribution: true }} nodesConnectable={false} zoomOnScroll={false}>
            <Background color="#E4E0D8" gap={24} />
          </ReactFlow>
        </div>
      </Card>
      <Card title="Live events">
        {log.length === 0 ? (
          <p className="text-muted">Waiting for events. Start a session in Training control to see transfers.</p>
        ) : (
          <ul className="num max-h-72 space-y-1 overflow-auto text-[13px]">
            {log.map((e) => (
              <li key={e.seq}>
                <span className="text-muted">{new Date(e.ts * 1000).toLocaleTimeString()}</span> {e.type}
                {e.type === "transfer" && ` ${e.direction === "send" ? "→" : "←"} ${e.node_id} ${bytes(Number(e.bytes))} (${e.payload})`}
                {e.type === "round_aggregated" && ` round ${e.round} → ${e.version}; used ${(e.used as string[]).join(", ")}${(e.excluded as string[]).length ? `; excluded ${(e.excluded as string[]).join(", ")}` : ""}`}
                {e.type === "round_evaluated" && ` round ${e.round}`}
                {e.type === "status" && ` ${e.status}`}
                {e.type === "quarantine" && ` ${e.node_id} ${e.quarantined ? "quarantined" : "released"}`}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
