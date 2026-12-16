import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { CHART, num } from "@/lib/format";
import { Card, Empty, ErrorState, Loading, PageHeader, Table } from "@/components/ui";
import { RunJob, useJobs, useRegistry } from "./common";

export default function RExperiments() {
  const reg = useRegistry();
  const ext = useJobs("external");
  const versions = (reg.data ?? []).filter((v) => v.session_id != null);
  const sessions = [...new Set(versions.map((v) => v.session_id))];
  const maxRound = Math.max(0, ...versions.map((v) => v.round));
  const data = Array.from({ length: maxRound }, (_, i) => {
    const o: Record<string, number | null> = { round: i + 1 };
    for (const s of sessions) o[`s${s}`] = versions.find((v) => v.session_id === s && v.round === i + 1)?.metrics.mean_auroc ?? null;
    return o;
  });
  const lastExt = ext.data?.find((j) => j.status === "done")?.result as { source: string; mean_auroc: number; n: number; version: string } | undefined;
  return (
    <div className="space-y-5 p-6">
      <PageHeader title="Experiment comparison" subtitle="Each training session is an experiment (strategy, DP, attack settings). Validation AUROC per round." />
      {reg.isLoading && <Loading />}
      {reg.isError && <ErrorState error={reg.error} />}
      <Card title="Learning curves by session">
        {data.length === 0 ? <Empty title="No federated sessions yet" /> : (
          <div className="h-80">
            <ResponsiveContainer>
              <LineChart data={data}>
                <CartesianGrid stroke="#E4E0D8" />
                <XAxis dataKey="round" />
                <YAxis domain={[0.4, 1]} />
                <Tooltip />
                <Legend />
                {sessions.map((s, i) => {
                  const strat = versions.find((v) => v.session_id === s)?.strategy;
                  return <Line key={s} dataKey={`s${s}`} name={`session ${s} (${strat})`} stroke={CHART[i % CHART.length]} strokeWidth={2} connectNulls />;
                })}
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
      </Card>
      <Card title="External validation (generalisation beyond the training distribution)">
        <RunJob kind="external" label="Run external validation" versions={reg.data ?? []} />
        {ext.data?.some((j) => j.status === "running") && <p className="mt-2 text-muted">Running…</p>}
        {lastExt ? (
          <p className="mt-3">Version <span className="num">{lastExt.version}</span> on <b>{lastExt.source}</b> ({lastExt.n} images): mean AUROC <b className="num">{num(lastExt.mean_auroc)}</b>.</p>
        ) : <p className="mt-3 text-muted">Mount CheXpert at the research node's state/external/chexpert to use real external data.</p>}
      </Card>
      <Card title="Sessions">
        <Table head={["Session", "Strategy", "Rounds", "Final val AUROC", "Excluded nodes"]} empty={!sessions.length}>
          {sessions.map((s) => {
            const vs = versions.filter((v) => v.session_id === s);
            const last = vs.sort((a, b) => b.round - a.round)[0];
            return <tr key={s}><td className="num px-3 py-2">{s}</td><td className="px-3 py-2">{last.strategy}</td><td className="num px-3 py-2">{vs.length}</td><td className="num px-3 py-2">{num(last.metrics.mean_auroc)}</td><td className="px-3 py-2">{[...new Set(vs.flatMap((v) => v.excluded))].join(", ") || "—"}</td></tr>;
          })}
        </Table>
      </Card>
    </div>
  );
}
