import { useMutation } from "@tanstack/react-query";
import clsx from "clsx";
import { FileUp, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { Button, Card, ErrorState, PageHeader } from "@/components/ui";

export default function UploadPage() {
  const [over, setOver] = useState(false);
  const nav = useNavigate();
  const m = useMutation({
    mutationFn: (file: File) => {
      const fd = new FormData();
      fd.append("file", file);
      return api<{ id: string; kept_tags: Record<string, string> }>("/api/studies/upload", { method: "POST", body: fd });
    },
    onSuccess: (r) => nav(`/study/${r.id}`),
  });
  const pick = (files: FileList | null) => files?.[0] && m.mutate(files[0]);
  return (
    <div className="max-w-3xl p-6">
      <PageHeader title="Upload a study" subtitle="PNG, JPG or DICOM. The file stays on this hospital's server; patient identifiers are stripped on ingest." />
      <Card>
        <label
          onDragOver={(e) => {
            e.preventDefault();
            setOver(true);
          }}
          onDragLeave={() => setOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setOver(false);
            pick(e.dataTransfer.files);
          }}
          className={clsx(
            "flex min-h-[220px] cursor-pointer flex-col items-center justify-center gap-3 rounded-lg border-2 border-dashed p-6 text-center",
            over ? "border-primary bg-primary-soft" : "border-border",
          )}
        >
          <FileUp className="h-10 w-10 text-muted" aria-hidden />
          <div className="text-[16px] font-medium">Drop a chest X-ray here, or click to choose a file</div>
          <div className="text-muted">Frontal (PA/AP) views. Lateral or non-chest images will be flagged.</div>
          <input type="file" accept=".png,.jpg,.jpeg,.dcm,application/dicom,image/png,image/jpeg" className="sr-only" onChange={(e) => pick(e.target.files)} />
          <Button variant="primary" type="button" loading={m.isPending} onClick={(e) => (e.currentTarget.previousElementSibling as HTMLInputElement)?.click()}>
            Choose file
          </Button>
        </label>
        <div className="mt-4 flex items-start gap-2 text-muted">
          <ShieldCheck className="mt-0.5 h-5 w-5 text-normal-ink" aria-hidden />
          DICOM headers are read through an allow-list of technical tags only (modality, view, size). Name, ID, dates, institution and all other tags are discarded; the image is stored as a plain PNG.
        </div>
        {m.isError && <div className="mt-4"><ErrorState error={m.error} /></div>}
      </Card>
    </div>
  );
}
