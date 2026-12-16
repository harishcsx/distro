import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useMemo, useState } from "react";
import { api, post } from "@/lib/api";
import { CHART, label, num, time } from "@/lib/format";
import type { Version } from "@/lib/adminTypes";
import { Badge, Button, Card, Empty, ErrorState, Field, Loading, PageHeader, Table, inputCls } from "@/components/ui";

export const LABELS = ["Atelectasis", "Cardiomegaly", "Effusion", "Infiltration", "Mass", "Nodule", "Pneumonia", "Pneumothorax", "Consolidation", "Edema", "Emphysema", "Fibrosis", "Pleural_Thickening", "Hernia"];
const perClass = (v?: Version) => v?.metrics.global_test?.per_class_auroc ?? v?.metrics.per_class_auroc ?? {};

export default function Registry() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["registry"], queryFn: () => api<Version[]>("/api/registry"), refetchInterval: 10000 });
  const versions = useMemo(() => q.data ?? [], [q.data]);
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const va = versions.find((v) => v.id === (a || versions.find((x) => x.status === "production")?.id));
  const vb = versions.find((v) => v.id === (b || versions.find((x) => x.id === "baseline")?.id || versions[0]?.id));
  const promote = useMutation({ mutationFn: ({ id, rollback }: { id: string; rollback?: boolean }) => post(`/api/registry/${id}/${rollback ? "rollback" : "promote"}`), onSuccess: () => qc.invalidateQueries({ queryKey: ["registry"] }) });
  const chart = LABELS.map((l) => ({ finding: label(l), A: perClass(va)[l] ?? null, B: perClass(vb)[l] ?? null }));
  const prod = versions.find((v) => v.status === "production");
  return (
    <div className="space-y-5 p-6">
      <PageHeader title="Global model registry" subtitle="Every federated round creates a version (hash, metrics, strategy, participants, ε). Promote to production or roll back to any version." />
      {q.isLoading && <Loading />}
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {promote.isError && <ErrorState error={promote.error} />}
      <Card title="Compare versions (per-class AUROC; global test set when available, else validation)">
        <div className="mb-3 flex flex-wrap gap-3">
          <Field label="Version A"><select className={inputCls} value={va?.id ?? ""} onChange={(e) => setA(e.target.value)}>{versions.map((v) => <option key={v.id}>{v.id}</option>)}</select></Field>
          <Field label="Version B"><select className={inputCls} value={vb?.id ?? ""} onChange={(e) => setB(e.target.value)}>{versions.map((v) => <option key={v.id}>{v.id}</option>)}</select></Field>
          <div className="flex items-end gap-4 pb-2 text-sm">
            <span>A mean: <b className="num">{num(va?.metrics.global_test?.mean_auroc ?? va?.metrics.mean_auroc)}</b></span>
            <span>B mean: <b className="num">{num(vb?.metrics.global_test?.mean_auroc ?? vb?.metrics.mean_auroc)}</b></span>
          </div>
        </div>
        {versions.length < 1 ? <Empty title="No versions" /> : (
          <div className="h-80">
            <ResponsiveContainer>
              <BarChart data={chart}>
                <CartesianGrid stroke="#E4E0D8" />
                <XAxis dataKey="finding" tick={{ fontSize: 11 }} interval={0} angle={-25} textAnchor="end" height={70} />
                <YAxis domain={[0, 1]} />
                <Tooltip />
                <Legend />
                <Bar dataKey="A" name={va?.id ?? "A"} fill={CHART[0]} />
                <Bar dataKey="B" name={vb?.id ?? "B"} fill={CHART[1]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
      </Card>
      <Card title="Versions">
        <Table head={["Version", "Status", "Strategy", "Created", "Participants", "Mean AUROC (val)", "Global test", "ε", "SHA-256", ""]} empty={versions.length === 0}>
          {versions.map((v) => (
            <tr key={v.id}>
              <td className="num px-3 py-2 font-medium">{v.id}</td>
              <td className="px-3 py-2"><Badge tone={v.status === "production" ? "normal" : v.status === "archived" ? "neutral" : "primary"}>{v.status}</Badge></td>
              <td className="px-3 py-2">{v.strategy}</td>
              <td className="whitespace-nowrap px-3 py-2">{time(v.created_at)}</td>
              <td className="px-3 py-2 text-sm">{v.participants.join(", ") || "—"}{v.excluded.length > 0 && <div className="text-critical">excluded: {v.excluded.join(", ")}</div>}</td>
              <td className="num px-3 py-2">{num(v.metrics.mean_auroc)}</td>
              <td className="num px-3 py-2">{num(v.metrics.global_test?.mean_auroc)}</td>
              <td className="num px-3 py-2 text-sm">{Object.keys(v.eps).length ? Object.entries(v.eps).map(([k, e]) => `${k.replace("hospital-", "")}:${num(e, 1)}`).join(" ") : "—"}</td>
              <td className="num px-3 py-2 text-muted">{v.sha256.slice(0, 10)}</td>
              <td className="px-3 py-2">
                {v.status !== "production" && (
                  <Button size="sm" variant={prod && v.created_at < prod.created_at ? "secondary" : "primary"} onClick={() => promote.mutate({ id: v.id, rollback: !!prod && v.created_at < prod.created_at })}>
                    {prod && v.created_at < prod.created_at ? "Roll back to" : "Promote"}
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </Table>
      </Card>
    </div>
  );
}
