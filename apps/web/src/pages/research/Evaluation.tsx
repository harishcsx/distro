import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { CHART, label, num } from "@/lib/format";
import { Badge, Card, Empty, ErrorState, Loading, PageHeader, Table } from "@/components/ui";
import { LABELS } from "../admin/Registry";
import { RunJob, useJobs, useRegistry } from "./common";

export default function REvaluation() {
  const reg = useRegistry();
  const jobs = useJobs("global_test");
  const versions = reg.data ?? [];
  const baseline = versions.find((v) => v.id === "baseline");
  const tested = versions.filter((v) => v.metrics.global_test?.mean_auroc != null && v.id !== "baseline");
  const fed = tested[tested.length - 1];
  const chart = LABELS.map((l) => ({ finding: label(l), federated: fed?.metrics.global_test?.per_class_auroc?.[l] ?? null, baseline: baseline?.metrics.global_test?.per_class_auroc?.[l] ?? null }));
  const running = jobs.data?.some((j) => j.status === "running");
  return (
    <div className="space-y-5 p-6">
      <PageHeader title="Global evaluation" subtitle="Held-out global test set (15% of patients, never used for training), evaluated at the research node. No hospital images are accessible here." />
      {reg.isLoading && <Loading />}
      {reg.isError && <ErrorState error={reg.error} onRetry={() => reg.refetch()} />}
      <Card title="Run final evaluation on the global test set">
        <RunJob kind="global_test" label="Evaluate" versions={versions} />
        {running && <p className="mt-2 text-muted">Evaluation running…</p>}
      </Card>
      <Card title="Federated vs centralised baseline (global test, per class AUROC)">
        {!fed || !baseline ? (
          <Empty title="Need both a federated version and the baseline evaluated">Evaluate the latest federated version above. The baseline is evaluated by scripts/train_baseline.py.</Empty>
        ) : (
          <>
            <p className="mb-2">
              Federated <span className="num">{fed.id}</span>: <b className="num">{num(fed.metrics.global_test?.mean_auroc)}</b> mean AUROC · Centralised baseline: <b className="num">{num(baseline.metrics.global_test?.mean_auroc)}</b>. Reported as measured.
            </p>
            <div className="h-80">
              <ResponsiveContainer>
                <BarChart data={chart}>
                  <CartesianGrid stroke="#E4E0D8" />
                  <XAxis dataKey="finding" tick={{ fontSize: 11 }} interval={0} angle={-25} textAnchor="end" height={70} />
                  <YAxis domain={[0, 1]} />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="federated" name={`Federated ${fed.id}`} fill={CHART[0]} />
                  <Bar dataKey="baseline" name="Centralised baseline" fill={CHART[4]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </>
        )}
      </Card>
      <Card title="All versions">
        <Table head={["Version", "Strategy", "Status", "Val AUROC (fed. eval)", "Global test AUROC", "ECE", "Per-site val AUROC"]} empty={versions.length === 0}>
          {versions.map((v) => (
            <tr key={v.id}>
              <td className="num px-3 py-2">{v.id}</td>
              <td className="px-3 py-2">{v.strategy}</td>
              <td className="px-3 py-2"><Badge tone={v.status === "production" ? "normal" : "neutral"}>{v.status}</Badge></td>
              <td className="num px-3 py-2">{num(v.metrics.mean_auroc)}</td>
              <td className="num px-3 py-2">{num(v.metrics.global_test?.mean_auroc)}</td>
              <td className="num px-3 py-2">{num(v.metrics.global_test?.ece)}</td>
              <td className="num px-3 py-2 text-sm">{Object.entries(v.metrics.per_site ?? {}).map(([k, s]) => `${k.replace("hospital-", "")}: ${num(s.mean_auroc, 2)}`).join(" · ") || "—"}</td>
            </tr>
          ))}
        </Table>
      </Card>
      <p className="text-sm text-muted">Note: NIH ChestX-ray14 labels were mined from reports by NLP and are noisy. In this build the data is SYNTHETIC unless Kaggle credentials were provided; these numbers then validate the pipeline, not clinical performance.</p>
    </div>
  );
}
