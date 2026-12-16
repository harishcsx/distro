import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { CHART, num } from "@/lib/format";
import { Card, Empty, ErrorState, Loading, PageHeader, Table } from "@/components/ui";
import { useRegistry } from "./common";

export default function RFairness() {
  const reg = useRegistry();
  const v = [...(reg.data ?? [])].reverse().find((x) => x.metrics.global_test?.fairness && x.id !== "baseline");
  const slices = Object.entries(v?.metrics.global_test?.fairness ?? {}).map(([k, s]) => ({ slice: k.replace(":", ": "), ...s }));
  return (
    <div className="space-y-5 p-6">
      <PageHeader title="Fairness slices" subtitle="Global-test performance by sex and age group (NIH metadata). Large gaps need investigation before deployment." />
      {reg.isLoading && <Loading />}
      {reg.isError && <ErrorState error={reg.error} onRetry={() => reg.refetch()} />}
      {reg.isSuccess && !v && (
        <Empty title="No sliced evaluation yet">Run a global-test evaluation from the Global evaluation page.</Empty>
      )}
      {v && (
        <Card title={`Version ${v.id}`}>
          <div className="h-64">
            <ResponsiveContainer>
              <BarChart data={slices}>
                <CartesianGrid stroke="#E4E0D8" />
                <XAxis dataKey="slice" />
                <YAxis domain={[0, 1]} />
                <Tooltip />
                <Bar dataKey="mean_auroc" name="mean AUROC" fill={CHART[0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <Table head={["Slice", "Images", "Mean AUROC", "ECE"]}>
            {slices.map((s) => <tr key={s.slice}><td className="px-3 py-2">{s.slice}</td><td className="num px-3 py-2">{s.n}</td><td className="num px-3 py-2">{num(s.mean_auroc)}</td><td className="num px-3 py-2">{num(s.ece)}</td></tr>)}
          </Table>
          <p className="mt-2 text-sm text-muted">Slices with fewer than 20 images are not reported.</p>
        </Card>
      )}
    </div>
  );
}
