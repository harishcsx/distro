import { useQuery } from "@tanstack/react-query";
import { CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "@/lib/api";
import { CHART, num, pct } from "@/lib/format";
import { Badge, Card, Empty, ErrorState, Loading, PageHeader } from "@/components/ui";

type Row = { ts: string; input_psi: number; embedding_psi: number; prediction_shift: number; agreement_rate: number | null; inference_count: number };
const lvl = (v: number) => (v > 0.25 ? <Badge tone="critical">major</Badge> : v > 0.1 ? <Badge tone="warning">moderate</Badge> : <Badge tone="normal">stable</Badge>);

export default function Drift() {
  const q = useQuery({ queryKey: ["drift"], queryFn: () => api<Record<string, Row[]>>("/api/drift"), refetchInterval: 10000 });
  return (
    <div className="space-y-5 p-6">
      <PageHeader title="Drift monitoring" subtitle="Nodes compute drift locally against their training reference and send only the scores. PSI < 0.1 stable, 0.1–0.25 moderate, > 0.25 major." />
      {q.isLoading && <Loading />}
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {q.data && Object.keys(q.data).length === 0 && <Empty title="No drift reports yet">Reports appear once a node has analysed at least 20 studies with the current model.</Empty>}
      <div className="grid gap-5 xl:grid-cols-2">
        {Object.entries(q.data ?? {}).map(([node, rows]) => {
          const last = rows[rows.length - 1];
          const data = rows.map((r, i) => ({ ...r, i: i + 1 }));
          return (
            <Card key={node} title={node} actions={<span className="text-sm text-muted">{last.inference_count} inferences</span>}>
              <div className="mb-3 grid grid-cols-2 gap-2 text-sm md:grid-cols-4">
                <div>Input PSI <span className="num">{num(last.input_psi, 2)}</span> {lvl(last.input_psi)}</div>
                <div>Embedding PSI <span className="num">{num(last.embedding_psi, 2)}</span> {lvl(last.embedding_psi)}</div>
                <div>Prediction shift <span className="num">{num(last.prediction_shift, 2)}</span> {lvl(last.prediction_shift)}</div>
                <div>Doctor agreement <span className="num">{pct(last.agreement_rate)}</span></div>
              </div>
              <div className="h-56">
                <ResponsiveContainer>
                  <LineChart data={data}>
                    <CartesianGrid stroke="#E4E0D8" />
                    <XAxis dataKey="i" />
                    <YAxis />
                    <Tooltip />
                    <Legend />
                    <ReferenceLine y={0.25} stroke="#B42318" strokeDasharray="4 4" />
                    <Line dataKey="input_psi" name="input PSI" stroke={CHART[0]} strokeWidth={2} />
                    <Line dataKey="embedding_psi" name="embedding PSI" stroke={CHART[1]} strokeWidth={2} />
                    <Line dataKey="prediction_shift" name="prediction shift" stroke={CHART[2]} strokeWidth={2} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </Card>
          );
        })}
      </div>
    </div>
  );
}
