import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  ChevronLeft,
  ChevronRight,
  Flag,
  Maximize2,
  PenSquare,
  Plus,
  ScanEye,
  Siren,
  X,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, blobUrl, post } from "@/lib/api";
import { decodeHeatmap } from "@/lib/colormap";
import { label, pct } from "@/lib/format";
import { URGENCY, type Finding, type StudyDetail } from "@/lib/types";
import { useHotkeys } from "@/lib/useHotkeys";
import { XrayViewer, type ViewerHandle } from "@/components/XrayViewer";
import { Badge, Button, ErrorState, Kbd, Loading, Modal, Notice, Severity } from "@/components/ui";
import { ShortcutHelp } from "./ShortcutHelp";

type Verdict = "agree" | "disagree" | "added";
type Rect = { x: number; y: number; w: number; h: number };

function ProbabilityBar({ f }: { f: Finding }) {
  const tone = !f.positive
    ? "bg-warmgrey"
    : f.severity === "critical"
      ? "bg-critical"
      : f.severity === "urgent"
        ? "bg-warning"
        : "bg-primary";
  return (
    <div className="relative h-2.5 w-full rounded bg-surface-2" aria-hidden>
      <div className={clsx("h-full rounded", tone)} style={{ width: `${Math.round(f.probability * 100)}%` }} />
      <div
        className="absolute -top-1 h-[18px] w-0.5 bg-text"
        style={{ left: `${Math.round(f.threshold * 100)}%` }}
        title="Alert threshold"
      />
    </div>
  );
}

export default function StudyView() {
  const { id = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const emergency = params.get("mode") === "emergency";
  const nav = useNavigate();
  const qc = useQueryClient();
  const viewer = useRef<ViewerHandle>(null);
  const [selected, setSelected] = useState(0);
  const [showHeat, setShowHeat] = useState(true);
  const [opacity, setOpacity] = useState(0.6);
  const [threshold, setThreshold] = useState(0.35);
  const [contour, setContour] = useState(false);
  const [drawMode, setDrawMode] = useState(false);
  const [regions, setRegions] = useState<Record<string, Rect>>({});
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [signOpen, setSignOpen] = useState(false);
  const [addOpen, setAddOpen] = useState(false);
  const [help, setHelp] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [img, setImg] = useState<string | null>(null);

  const q = useQuery({ queryKey: ["study", id], queryFn: () => api<StudyDetail>(`/api/studies/${id}`) });
  useEffect(() => {
    let url: string | null = null;
    setImg(null);
    blobUrl(`/api/studies/${id}/image`)
      .then((u) => {
        url = u;
        setImg(u);
      })
      .catch(() => setImg(null));
    return () => {
      if (url) URL.revokeObjectURL(url);
    };
  }, [id]);
  useEffect(() => {
    setSelected(0);
    setRegions({});
    setNotes({});
    setDrawMode(false);
  }, [id]);

  const study = q.data;
  const findings = useMemo(() => study?.ai?.findings ?? [], [study]);
  const me = sessionStorage.getItem("radiofed-auth") ? JSON.parse(sessionStorage.getItem("radiofed-auth")!).state.user?.username : "";
  const verdicts = useMemo(() => {
    const m: Record<string, Verdict> = {};
    for (const c of study?.corrections ?? []) if (c.doctor === me) m[c.label] = c.verdict;
    return m;
  }, [study, me]);
  const signed = study?.status === "signed";
  const visible = emergency ? findings.slice(0, 3) : findings;
  const current = visible[selected] ?? visible[0];
  const heat = useMemo(() => (current?.heatmap ? decodeHeatmap(current.heatmap) : null), [current]);

  const ids: string[] = JSON.parse(sessionStorage.getItem("radiofed-worklist") ?? "[]");
  const idx = ids.indexOf(id);
  const go = (d: number) => {
    const next = ids[idx + d];
    if (next) nav(`/study/${next}${emergency ? "?mode=emergency" : ""}`);
  };

  const correct = useMutation({
    mutationFn: (items: { label: string; verdict: Verdict | "clear"; note?: string; region?: Rect | null }[]) =>
      post<{ message: string }>(`/api/studies/${id}/corrections`, { items }),
    onSuccess: (r) => {
      setToast(r.message);
      qc.invalidateQueries({ queryKey: ["study", id] });
    },
  });
  const flag = useMutation({
    mutationFn: () => post(`/api/studies/${id}/flag`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["study", id] }),
  });

  const setVerdict = (f: Finding | undefined, v: Verdict) => {
    if (!f || signed) return;
    const clear = verdicts[f.label] === v;
    correct.mutate([{ label: f.label, verdict: clear ? "clear" : v, note: notes[f.label] ?? "", region: regions[f.label] ?? null }]);
  };

  useHotkeys(
    {
      h: () => setShowHeat((s) => !s),
      c: () => setContour((s) => !s),
      j: () => go(1),
      k: () => go(-1),
      a: () => setVerdict(current, "agree"),
      d: () => setVerdict(current, "disagree"),
      m: () => !signed && setAddOpen(true),
      s: () => !signed && study?.ai && setSignOpen(true),
      e: () => setParams(emergency ? {} : { mode: "emergency" }),
      f: () => flag.mutate(),
      "+": () => viewer.current?.zoomIn(),
      "=": () => viewer.current?.zoomIn(),
      "-": () => viewer.current?.zoomOut(),
      "0": () => viewer.current?.reset(),
      w: () => viewer.current?.cycleWindow(),
      "?": () => setHelp(true),
      Escape: () => nav("/worklist"),
      ...Object.fromEntries([1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => [String(n), () => n <= visible.length && setSelected(n - 1)])),
    },
    !signOpen && !addOpen && !help,
  );
  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), 5000);
    return () => clearTimeout(t);
  }, [toast]);

  if (q.isLoading)
    return (
      <div className="p-6">
        <Loading what="Opening study and running AI" />
      </div>
    );
  if (q.isError)
    return (
      <div className="p-6">
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      </div>
    );
  if (!study) return null;
  const ai = study.ai;
  const level = URGENCY[study.urgency] ?? "normal";

  const header = (
    <div className="flex flex-wrap items-center gap-3 border-b border-border bg-surface px-4 py-2">
      <Button variant="ghost" size="sm" onClick={() => nav("/worklist")} aria-label="Back to worklist">
        <ArrowLeft className="h-4 w-4" /> Worklist
      </Button>
      <span className="num text-[18px] font-semibold">{study.accession}</span>
      <span className="text-muted">{[study.sex, study.age != null ? `${study.age} y` : null, study.view].filter(Boolean).join(" · ")}</span>
      {ai && <Severity level={level} />}
      {signed && (
        <Badge tone="normal">
          <Check className="h-3.5 w-3.5" />
          Signed
        </Badge>
      )}
      {study.flagged && (
        <Badge tone="critical">
          <Flag className="h-3.5 w-3.5" />
          Flagged
        </Badge>
      )}
      <div className="ml-auto flex items-center gap-2">
        <Button size="sm" variant="ghost" onClick={() => go(-1)} disabled={idx <= 0} aria-label="Previous study (K)">
          <ChevronLeft className="h-4 w-4" /> <Kbd>K</Kbd>
        </Button>
        <Button size="sm" variant="ghost" onClick={() => go(1)} disabled={idx < 0 || idx >= ids.length - 1} aria-label="Next study (J)">
          <Kbd>J</Kbd> <ChevronRight className="h-4 w-4" />
        </Button>
        <Button size="sm" onClick={() => flag.mutate()}>
          <Flag className="h-4 w-4" /> Flag <Kbd>F</Kbd>
        </Button>
        <Button size="sm" variant={emergency ? "danger" : "secondary"} onClick={() => setParams(emergency ? {} : { mode: "emergency" })}>
          <Siren className="h-4 w-4" /> {emergency ? "Exit emergency" : "Emergency"} <Kbd>E</Kbd>
        </Button>
      </div>
    </div>
  );

  const viewerBlock = (
    <div className="relative h-full min-h-[360px]">
      <XrayViewer
        ref={viewer}
        src={img}
        heatmap={heat}
        heatmapSize={ai?.heatmap_size ?? 64}
        showHeatmap={showHeat}
        opacity={opacity}
        threshold={threshold}
        contour={contour}
        region={current?.region}
        drawMode={drawMode}
        drawnRegion={current ? regions[current.label] : null}
        onRegionDrawn={(r) => {
          if (!current) return;
          setRegions((m) => ({ ...m, [current.label]: r }));
          setDrawMode(false);
          setToast(`Region attached to ${label(current.label)}. Press A or D to save it with your verdict.`);
        }}
        label={`Chest X-ray ${study.accession}${showHeat && current ? `, heatmap for ${current.display}` : ""}`}
      />
      {showHeat && current && (
        <div className="pointer-events-none absolute left-2 right-2 top-2 flex flex-col items-start gap-1">
          <div className="rounded bg-black/70 px-3 py-1.5 text-[15px] text-[#EDEAE4]">
            Showing why: <b>{current.display}</b> <span className="num">({current.probability.toFixed(2)})</span>
            {current.caption && <span className="text-[#B3ADA3]"> · {current.caption}</span>}
          </div>
          <div className="rounded bg-black/70 px-2 py-1 text-[12px] text-[#B3ADA3]">
            Heatmap shows where the model looked, not proof of disease.
          </div>
        </div>
      )}
    </div>
  );

  const warnings = ai && (ai.ood.flagged || !ai.quality.ok) && (
    <div role="alert" className="flex items-start gap-2 rounded-md border border-warning bg-warning-soft p-3 text-warning-ink">
      <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" aria-hidden />
      <div className="text-text">
        <b className="text-warning-ink">Image check:</b>{" "}
        {[...ai.quality.issues, ai.ood.flagged ? "image looks unlike this model's training data (out-of-distribution)" : null]
          .filter(Boolean)
          .join("; ")}
        . AI output on this image is unreliable; read it without relying on the AI.
      </div>
    </div>
  );

  const findingRow = (f: Finding, i: number, big = false) => {
    const v = verdicts[f.label];
    return (
      <li key={f.label}>
        <div
          className={clsx(
            "rounded-md border p-3",
            i === selected ? "border-primary bg-primary-soft" : "border-border bg-surface hover:bg-surface-2",
          )}
        >
          {/* The selectable summary is its own button; verdict controls sit beside it, not inside it. */}
          <button type="button" aria-pressed={i === selected} onClick={() => setSelected(i)} className="block w-full rounded text-left">
            <div className="flex items-center gap-2">
              <Kbd>{i + 1}</Kbd>
              <span className={clsx("font-medium", big ? "text-[20px]" : "text-finding", !f.positive && "text-muted")}>{f.display}</span>
              <span className={clsx("num ml-auto", big ? "text-[20px]" : "text-[16px]")}>{pct(f.probability)}</span>
            </div>
            <div className="mt-2">
              <ProbabilityBar f={f} />
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              {f.positive && <Severity level={f.severity} />}
              {!f.positive && <span className="text-sm text-muted">Below alert threshold ({pct(f.threshold)})</span>}
              {f.needs_review && (
                <Badge tone="warning">
                  <ScanEye className="h-3.5 w-3.5" aria-hidden /> Needs radiologist review
                </Badge>
              )}
              {v && (
                <Badge tone={v === "agree" ? "normal" : v === "added" ? "primary" : "critical"}>
                  {v === "agree" ? (
                    <Check className="h-3.5 w-3.5" />
                  ) : v === "added" ? (
                    <Plus className="h-3.5 w-3.5" />
                  ) : (
                    <X className="h-3.5 w-3.5" />
                  )}
                  {v === "agree" ? "You agreed" : v === "added" ? "You added" : "You disagreed"}
                </Badge>
              )}
              {regions[f.label] && <Badge tone="primary">Region drawn</Badge>}
            </div>
          </button>
          {i === selected && !signed && (
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <Button
                size="sm"
                variant={v === "agree" ? "primary" : "secondary"}
                onClick={() => setVerdict(f, "agree")}
                aria-label={`Agree with ${f.display}`}
              >
                <Check className="h-4 w-4" /> Agree <Kbd>A</Kbd>
              </Button>
              <Button
                size="sm"
                variant={v === "disagree" ? "danger" : "secondary"}
                onClick={() => setVerdict(f, "disagree")}
                aria-label={`Disagree with ${f.display}`}
              >
                <X className="h-4 w-4" /> Disagree <Kbd>D</Kbd>
              </Button>
              {!big && (
                <Button size="sm" variant={drawMode ? "primary" : "ghost"} onClick={() => setDrawMode((d) => !d)}>
                  <PenSquare className="h-4 w-4" /> {drawMode ? "Drag on image…" : "Draw region"}
                </Button>
              )}
              {!big && (
                <input
                  className="min-h-[34px] flex-1 rounded-md border border-border bg-surface px-2 text-[14px]"
                  placeholder="Optional note"
                  value={notes[f.label] ?? ""}
                  onChange={(e) => setNotes((n) => ({ ...n, [f.label]: e.target.value }))}
                  aria-label={`Note for ${f.display}`}
                />
              )}
            </div>
          )}
        </div>
      </li>
    );
  };

  if (emergency) {
    return (
      <div className="flex h-full flex-col">
        {header}
        <div className="flex min-h-0 flex-1">
          <div className="min-w-0 flex-[3]">{viewerBlock}</div>
          <aside className="flex w-[380px] shrink-0 flex-col gap-3 overflow-auto border-l border-border bg-surface p-4">
            <h2 className="flex items-center gap-2 text-[18px] font-semibold text-critical">
              <Siren className="h-5 w-5" aria-hidden /> Emergency read
            </h2>
            {warnings}
            {!ai && <Loading what="Running AI" />}
            <ol className="space-y-2">{visible.map((f, i) => findingRow(f, i, true))}</ol>
            <Button size="lg" variant={showHeat ? "secondary" : "primary"} onClick={() => setShowHeat((s) => !s)}>
              Heatmap {showHeat ? "off" : "on"} <Kbd>H</Kbd>
            </Button>
            {!signed && ai && (
              <Button size="lg" variant="primary" onClick={() => setSignOpen(true)}>
                Sign off <Kbd>S</Kbd>
              </Button>
            )}
            {toast && (
              <div role="status" className="rounded-md bg-normal-soft p-3 text-normal-ink">
                {toast}
              </div>
            )}
            <Notice className="mt-auto" />
          </aside>
        </div>
        {ai && (
          <SignOffDialog
            open={signOpen}
            onOpenChange={setSignOpen}
            study={study}
            verdicts={verdicts}
            onDone={() => {
              setToast(`Signed ${study.accession}. ${idx < ids.length - 1 ? "Next study opened." : "Worklist complete."}`);
              go(1);
            }}
          />
        )}
      </div>
    );
  }

  const negatives = findings.filter((f) => !f.positive && verdicts[f.label] !== "added");
  return (
    <div className="flex h-full flex-col">
      {header}
      <div className="flex min-h-0 flex-1">
        <div className="flex min-w-0 flex-[2] flex-col" style={{ minWidth: "65%" }}>
          <div className="min-h-0 flex-1">{viewerBlock}</div>
          <div className="flex flex-wrap items-center gap-4 border-t border-border bg-surface px-4 py-2 text-[14px]">
            <label className="inline-flex min-h-[40px] items-center gap-2">
              <input
                type="checkbox"
                className="h-5 w-5 accent-[var(--primary)]"
                checked={showHeat}
                onChange={(e) => setShowHeat(e.target.checked)}
              />
              Heatmap <Kbd>H</Kbd>
            </label>
            <label className="inline-flex items-center gap-2">
              Opacity
              <input
                type="range"
                min={0.1}
                max={1}
                step={0.05}
                value={opacity}
                onChange={(e) => setOpacity(+e.target.value)}
                aria-label="Heatmap opacity"
              />
              <span className="num w-10">{Math.round(opacity * 100)}%</span>
            </label>
            <label className="inline-flex items-center gap-2">
              Hide below
              <input
                type="range"
                min={0}
                max={0.9}
                step={0.05}
                value={threshold}
                onChange={(e) => setThreshold(+e.target.value)}
                aria-label="Heatmap threshold"
              />
              <span className="num w-10">{Math.round(threshold * 100)}%</span>
            </label>
            <label className="inline-flex min-h-[40px] items-center gap-2">
              <input
                type="checkbox"
                className="h-5 w-5 accent-[var(--primary)]"
                checked={contour}
                onChange={(e) => setContour(e.target.checked)}
              />
              Contour <Kbd>C</Kbd>
            </label>
            <span className="ml-auto flex items-center gap-1 text-muted">
              <Button size="sm" variant="ghost" onClick={() => viewer.current?.cycleWindow()}>
                W/L <Kbd>W</Kbd>
              </Button>
              <Button size="sm" variant="ghost" onClick={() => viewer.current?.reset()} aria-label="Reset view">
                <Maximize2 className="h-4 w-4" /> <Kbd>0</Kbd>
              </Button>
              <span className="text-[12px]">Drag: pan · right-drag: window/level · wheel: zoom</span>
            </span>
          </div>
        </div>
        <aside className="flex w-[35%] min-w-[360px] max-w-[520px] flex-col overflow-hidden border-l border-border bg-bg">
          <div className="flex-1 space-y-3 overflow-auto p-4">
            {warnings}
            {!ai && <Loading what="Running AI" />}
            {ai && (
              <>
                <div className="flex items-center justify-between">
                  <h2 className="text-[16px] font-semibold">AI findings</h2>
                  <span className="num text-[12px] text-muted">
                    model {ai.model_version} · {ai.latency_ms} ms
                  </span>
                </div>
                <ol className="space-y-2" aria-label="Findings ranked by calibrated probability">
                  {visible.map((f, i) => findingRow(f, i))}
                </ol>
                {!signed && (
                  <Button variant="ghost" onClick={() => setAddOpen(true)}>
                    <Plus className="h-4 w-4" /> Add missing finding <Kbd>M</Kbd>
                  </Button>
                )}
                <section className="rounded-md border border-border bg-surface p-3">
                  <div className="mb-1 flex items-center gap-2">
                    <Badge tone="warning">AI draft</Badge>
                    <span className="text-sm text-muted">Template-based; edit when signing off</span>
                  </div>
                  <p className="text-[15px]">{signed ? study.report?.impression : ai.impression}</p>
                </section>
              </>
            )}
            {signed && study.report && (
              <section className="rounded-md border border-normal bg-normal-soft p-3">
                <div className="font-medium text-normal-ink">Signed by {study.report.doctor}</div>
                <div className="text-sm">
                  {new Date(study.report.ts).toLocaleString()} · AI version <span className="num">{study.report.ai_version}</span>
                </div>
                <div className="mt-1 text-sm">
                  Final: {study.report.final_findings.map(label).join(", ") || "no finding"}. Added:{" "}
                  {study.report.changes.added.map(label).join(", ") || "none"}; removed:{" "}
                  {study.report.changes.removed.map(label).join(", ") || "none"}.
                </div>
              </section>
            )}
            {toast && (
              <div role="status" className="rounded-md bg-normal-soft p-3 text-normal-ink">
                {toast}
              </div>
            )}
            {correct.isError && <ErrorState error={correct.error} />}
          </div>
          <div className="space-y-2 border-t border-border bg-surface p-4">
            {!signed && ai && (
              <Button variant="primary" size="lg" className="w-full" onClick={() => setSignOpen(true)}>
                Sign off read <Kbd>S</Kbd>
              </Button>
            )}
            {signed && (
              <Button variant="primary" size="lg" className="w-full" onClick={() => go(1)} disabled={idx >= ids.length - 1}>
                Next study <Kbd>J</Kbd>
              </Button>
            )}
            <Notice />
          </div>
        </aside>
      </div>
      {ai && <SignOffDialog open={signOpen} onOpenChange={setSignOpen} study={study} verdicts={verdicts} onDone={() => undefined} />}
      <Modal open={addOpen} onOpenChange={setAddOpen} title="Add a missing finding">
        <p className="mb-3 text-muted">Pick a finding the AI did not flag. Use arrow keys and Enter.</p>
        <select
          data-autofocus
          size={Math.min(10, Math.max(2, negatives.length))}
          className="w-full rounded-md border border-border bg-surface p-1 text-[16px]"
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              const v = (e.target as HTMLSelectElement).value;
              if (v) {
                correct.mutate([{ label: v, verdict: "added", region: regions[v] ?? null }]);
                setAddOpen(false);
              }
            }
          }}
          onDoubleClick={(e) => {
            const v = (e.target as HTMLSelectElement).value;
            if (v) {
              correct.mutate([{ label: v, verdict: "added" }]);
              setAddOpen(false);
            }
          }}
          aria-label="Missing finding"
          defaultValue={negatives[0]?.label}
        >
          {negatives.map((f) => (
            <option key={f.label} value={f.label} className="p-2">
              {f.display} (AI {pct(f.probability)})
            </option>
          ))}
        </select>
      </Modal>
      <ShortcutHelp open={help} onOpenChange={setHelp} />
    </div>
  );
}

function SignOffDialog({
  open,
  onOpenChange,
  study,
  verdicts,
  onDone,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  study: StudyDetail;
  verdicts: Record<string, Verdict>;
  onDone: () => void;
}) {
  const qc = useQueryClient();
  const ai = study.ai!;
  const initial = useMemo(() => {
    const s = new Set(ai.findings.filter((f) => f.positive).map((f) => f.label));
    for (const [lab, v] of Object.entries(verdicts)) {
      if (v === "added") s.add(lab);
      if (v === "disagree") {
        const f = ai.findings.find((x) => x.label === lab);
        if (f?.positive) s.delete(lab);
        else s.add(lab);
      }
    }
    return s;
  }, [ai, verdicts]);
  const [final, setFinal] = useState<Set<string>>(initial);
  const [text, setText] = useState(ai.impression);
  useEffect(() => {
    if (open) {
      setFinal(new Set(initial));
      setText(ai.impression);
    }
  }, [open, initial, ai.impression]);
  const m = useMutation({
    mutationFn: () => post(`/api/studies/${study.id}/signoff`, { final_findings: [...final], impression: text }),
    onSuccess: () => {
      onOpenChange(false);
      qc.invalidateQueries({ queryKey: ["study", study.id] });
      qc.invalidateQueries({ queryKey: ["studies"] });
      onDone();
    },
  });
  return (
    <Modal open={open} onOpenChange={onOpenChange} title="Sign off this read" wide>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          m.mutate();
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.ctrlKey || e.metaKey || (e.target as HTMLElement).tagName !== "TEXTAREA")) {
            e.preventDefault();
            m.mutate();
          }
        }}
        className="space-y-4"
      >
        <fieldset>
          <legend className="mb-2 font-medium">Final findings (your read)</legend>
          <div className="grid grid-cols-2 gap-1">
            {ai.findings.map((f) => (
              <label key={f.label} className="flex min-h-[36px] items-center gap-2">
                <input
                  type="checkbox"
                  className="h-5 w-5 accent-[var(--primary)]"
                  checked={final.has(f.label)}
                  onChange={(e) => {
                    const s = new Set(final);
                    if (e.target.checked) s.add(f.label);
                    else s.delete(f.label);
                    setFinal(s);
                  }}
                />
                {f.display}
                {f.positive && <span className="text-sm text-muted">(AI)</span>}
              </label>
            ))}
          </div>
        </fieldset>
        <label className="block">
          <span className="mb-1 flex items-center gap-2 font-medium">
            Impression <Badge tone="warning">AI draft, edit freely</Badge>
          </span>
          <textarea
            className="min-h-[110px] w-full rounded-md border border-border bg-surface p-2"
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
        </label>
        <p className="text-sm text-muted">
          The report records AI version <span className="num">{study.ai_version}</span>, your changes and the time. <Kbd>Enter</Kbd> to
          confirm (<Kbd>Ctrl+Enter</Kbd> inside the text box).
        </p>
        {m.isError && <ErrorState error={m.error} />}
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" loading={m.isPending} data-autofocus>
            Confirm sign-off
          </Button>
        </div>
      </form>
    </Modal>
  );
}
