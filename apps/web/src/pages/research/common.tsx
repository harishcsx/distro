import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, post } from "@/lib/api";
import type { Version } from "@/lib/adminTypes";
import { Button, ErrorState, Field, inputCls } from "@/components/ui";

export const useRegistry = () =>
  useQuery({ queryKey: ["research-registry"], queryFn: () => api<Version[]>("/api/research/registry"), refetchInterval: 15000 });

export interface Job { id: number; kind: string; status: string; result: Record<string, unknown>; error: string; params: { version?: string } }
export const useJobs = (kind: string) =>
  useQuery({ queryKey: ["jobs", kind], queryFn: () => api<Job[]>(`/api/jobs?kind=${kind}`), refetchInterval: 4000 });

export function RunJob({ kind, label, versions }: { kind: string; label: string; versions: Version[] }) {
  const qc = useQueryClient();
  const [version, setVersion] = useState("");
  const m = useMutation({
    mutationFn: () => post("/api/jobs", { kind, version: version || versions.find((v) => v.status === "production")?.id }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["jobs", kind] }),
  });
  return (
    <div className="flex flex-wrap items-end gap-2">
      <Field label="Model version">
        <select className={inputCls} value={version} onChange={(e) => setVersion(e.target.value)}>
          <option value="">Production</option>
          {versions.map((v) => <option key={v.id} value={v.id}>{v.id}</option>)}
        </select>
      </Field>
      <Button variant="primary" onClick={() => m.mutate()} loading={m.isPending}>{label}</Button>
      {m.isError && <ErrorState error={m.error} />}
    </div>
  );
}
