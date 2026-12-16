import { label, num, pct } from "@/lib/format";
import { Badge, Card, Empty, ErrorState, Loading, PageHeader, Table } from "@/components/ui";
import { RunJob, useJobs, useRegistry } from "./common";

type Res = { version: string; pointing_game: number | null; mean_iou: number | null; boxes_evaluated: number; per_label: Record<string, { n: number; pointing_game: number; mean_iou: number }>; randomisation_spearman: number | null; randomisation_passed: boolean; randomisation_note: string };

export default function RXai() {
  const reg = useRegistry();
  const jobs = useJobs("xai_sanity");
  const last = jobs.data?.find((j) => j.status === "done");
  const r = last?.result as Res | undefined;
  return (
    <div className="space-y-5 p-6">
      <PageHeader title="XAI sanity checks" subtitle="Do Grad-CAM heatmaps explain the model, and do they land on annotated findings?" />
      <Card title="Run checks"><RunJob kind="xai_sanity" label="Run sanity checks" versions={reg.data ?? []} />
        {jobs.data?.some((j) => j.status === "running") && <p className="mt-2 text-muted">Running…</p>}
        {jobs.data?.[0]?.status === "failed" && <ErrorState error={jobs.data[0].error} />}
      </Card>
      {jobs.isLoading && <Loading />}
      {!r ? <Empty title="No results yet">Run the checks above.</Empty> : (
        <>
          <div className="grid gap-5 lg:grid-cols-2">
            <Card title="Model-randomisation test">
              <div className="flex items-center gap-3">
                <span className="num text-[28px] font-semibold">{num(r.randomisation_spearman, 2)}</span>
                <Badge tone={r.randomisation_passed ? "normal" : "critical"}>{r.randomisation_passed ? "passed" : "failed"}</Badge>
              </div>
              <p className="mt-2 text-muted">Rank correlation between heatmaps of the trained model and a model with randomised top layers. Low = heatmaps depend on what the model learned (good). {r.randomisation_note}</p>
            </Card>
            <Card title="Localisation vs bounding boxes">
              <div className="flex gap-6">
                <div><div className="text-sm text-muted">Pointing game</div><div className="num text-[28px] font-semibold">{pct(r.pointing_game)}</div></div>
                <div><div className="text-sm text-muted">Mean IoU</div><div className="num text-[28px] font-semibold">{num(r.mean_iou, 2)}</div></div>
                <div><div className="text-sm text-muted">Boxes</div><div className="num text-[28px] font-semibold">{r.boxes_evaluated}</div></div>
              </div>
              <p className="mt-2 text-muted">Boxes: NIH's ~1,000 radiologist annotations (or the SYNTHETIC generator's boxes in this build), only for images held by the research node.</p>
            </Card>
          </div>
          <Card title={`Per finding (version ${r.version})`}>
            <Table head={["Finding", "Boxes", "Pointing game", "Mean IoU"]} empty={!Object.keys(r.per_label).length}>
              {Object.entries(r.per_label).map(([k, v]) => (
                <tr key={k}><td className="px-3 py-2">{label(k)}</td><td className="num px-3 py-2">{v.n}</td><td className="num px-3 py-2">{pct(v.pointing_game)}</td><td className="num px-3 py-2">{num(v.mean_iou, 2)}</td></tr>
              ))}
            </Table>
          </Card>
        </>
      )}
    </div>
  );
}
