import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, post } from "@/lib/api";
import { label, num } from "@/lib/format";
import type { Version } from "@/lib/adminTypes";
import { Button, Card, ErrorState, Field, Loading, PageHeader, Table, inputCls } from "@/components/ui";
import { LABELS } from "./Registry";
import { DEFAULT_CFG } from "./Training";

export default function FineTune() {
  const qc = useQueryClient();
  const nav = useNavigate();
  const q = useQuery({ queryKey: ["registry"], queryFn: () => api<Version[]>("/api/registry") });
  const prod = q.data?.find((v) => v.status === "production");
  const [temp, setTemp] = useState(1);
  const [thr, setThr] = useState<number[]>(LABELS.map(() => 0.5));
  const [ft, setFt] = useState({ rounds: 1, lr: 0.00003, max_steps: 10, strategy: "fedprox" });
  useEffect(() => {
    if (prod) {
      setTemp(prod.calibration.temperature ?? 1);
      setThr(prod.calibration.thresholds ?? LABELS.map(() => 0.5));
    }
  }, [prod]);
  const save = useMutation({
    mutationFn: () => post(`/api/registry/${prod!.id}/calibration`, { temperature: temp, thresholds: Object.fromEntries(LABELS.map((l, i) => [l, thr[i]])) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["registry"] }),
  });
  const launch = useMutation({
    mutationFn: () => post("/api/training/start", { ...DEFAULT_CFG, ...ft }),
    onSuccess: () => nav("/admin/training"),
  });
  if (q.isLoading) return <div className="p-6"><Loading /></div>;
  if (q.isError) return <div className="p-6"><ErrorState error={q.error} onRetry={() => q.refetch()} /></div>;
  return (
    <div className="space-y-5 p-6">
      <PageHeader title="Fine-tuning panel" subtitle={`Production model ${prod?.id ?? "—"}. Calibration was fitted on the research node's validation slice (${prod?.calibration.source ?? "default"}); overrides are audited.`} />
      <Card title="Calibration and per-class thresholds" actions={<Button variant="primary" onClick={() => save.mutate()} loading={save.isPending} disabled={!prod}>Save to {prod?.id}</Button>}>
        <div className="mb-4 max-w-xs">
          <Field label="Temperature (T > 1 softens over-confident probabilities)"><input type="number" step={0.05} className={inputCls} value={temp} onChange={(e) => setTemp(+e.target.value)} /></Field>
        </div>
        <Table head={["Finding", "Threshold", "", "Validation AUROC"]}>
          {LABELS.map((l, i) => (
            <tr key={l}>
              <td className="px-3 py-2">{label(l)}</td>
              <td className="w-80 px-3 py-2"><input type="range" min={0.01} max={0.99} step={0.01} value={thr[i]} onChange={(e) => setThr(thr.map((t, j) => (j === i ? +e.target.value : t)))} className="w-full" aria-label={`Threshold for ${label(l)}`} /></td>
              <td className="num px-3 py-2">{thr[i].toFixed(2)}</td>
              <td className="num px-3 py-2">{num(prod?.metrics.per_class_auroc?.[l])}</td>
            </tr>
          ))}
        </Table>
        {save.isError && <ErrorState error={save.error} />}
        {save.isSuccess && <p className="mt-2 text-normal-ink">Saved. Nodes pick up the new calibration on their next heartbeat.</p>}
      </Card>
      <Card title="Launch a fine-tune round">
        <div className="grid max-w-3xl grid-cols-4 gap-3">
          <Field label="Strategy"><select className={inputCls} value={ft.strategy} onChange={(e) => setFt({ ...ft, strategy: e.target.value })}><option value="fedprox">FedProx</option><option value="fedavg">FedAvg</option><option value="fedbn">FedBN</option></select></Field>
          <Field label="Rounds"><input type="number" className={inputCls} value={ft.rounds} onChange={(e) => setFt({ ...ft, rounds: +e.target.value })} /></Field>
          <Field label="Learning rate"><input type="number" step={0.00001} className={inputCls} value={ft.lr} onChange={(e) => setFt({ ...ft, lr: +e.target.value })} /></Field>
          <Field label="Max steps / round"><input type="number" className={inputCls} value={ft.max_steps} onChange={(e) => setFt({ ...ft, max_steps: +e.target.value })} /></Field>
        </div>
        <p className="mt-2 text-muted">Starts from the production model with a low learning rate; includes doctors' corrections at each hospital.</p>
        {launch.isError && <ErrorState error={launch.error} />}
        <Button className="mt-3" variant="primary" onClick={() => launch.mutate()} loading={launch.isPending}>Launch fine-tune</Button>
      </Card>
    </div>
  );
}
