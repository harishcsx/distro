import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, post } from "@/lib/api";
import { ago, num } from "@/lib/format";
import type { NodeRow } from "@/lib/adminTypes";
import { Badge, Button, Card, ErrorState, Field, Loading, Modal, PageHeader, Table, inputCls } from "@/components/ui";

export default function Nodes() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["nodes"], queryFn: () => api<NodeRow[]>("/api/nodes"), refetchInterval: 5000 });
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ id: "", kind: "hospital", display_name: "" });
  const [key, setKey] = useState<{ id: string; api_key: string } | null>(null);
  const done = () => qc.invalidateQueries({ queryKey: ["nodes"] });
  const register = useMutation({ mutationFn: () => post<{ id: string; api_key: string }>("/api/nodes", form), onSuccess: (r) => { setKey(r); setOpen(false); done(); } });
  const rotate = useMutation({ mutationFn: (id: string) => post<{ id: string; api_key: string }>(`/api/nodes/${id}/rotate-key`), onSuccess: (r) => { setKey(r); done(); } });
  const deregister = useMutation({ mutationFn: (id: string) => api(`/api/nodes/${id}`, { method: "DELETE" }), onSuccess: done });
  const activate = useMutation({ mutationFn: (id: string) => post(`/api/nodes/${id}/activate`), onSuccess: done });
  return (
    <div className="space-y-5 p-6">
      <PageHeader title="Node management" subtitle="Health, registration and credentials. Dataset sizes are counts only." actions={<Button variant="primary" onClick={() => setOpen(true)}>Register node</Button>} />
      {key && (
        <div className="rounded-lg border border-warning bg-warning-soft p-4">
          <div className="font-semibold">API key for {key.id} (shown once)</div>
          <code className="num mt-1 block break-all">{key.api_key}</code>
          <p className="mt-1 text-sm text-muted">Put it in the node's <code>.env</code> as RADIOFED_NODE_API_KEY, then restart the node.</p>
          <Button size="sm" className="mt-2" onClick={() => setKey(null)}>I have stored it</Button>
        </div>
      )}
      <Card>
        {q.isLoading && <Loading />}
        {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
        {q.data && (
          <Table head={["Node", "Health", "Last heartbeat", "Train images", "CPU / GPU", "Model", "ε", "Actions"]} empty={q.data.length === 0}>
            {q.data.map((n) => (
              <tr key={n.id}>
                <td className="px-3 py-2"><div className="font-medium">{n.display_name}</div><div className="num text-sm text-muted">{n.id} · {n.kind}</div></td>
                <td className="px-3 py-2">
                  <div className="flex flex-wrap gap-1">
                    {!n.active ? <Badge>deregistered</Badge> : <Badge tone={n.online ? "normal" : "critical"}>{n.online ? "online" : "offline"}</Badge>}
                    {n.quarantined && <Badge tone="critical">quarantined</Badge>}
                    {n.status.approved === false && <Badge tone="warning">held by hospital</Badge>}
                  </div>
                </td>
                <td className="px-3 py-2 text-muted">{ago(n.last_heartbeat)}</td>
                <td className="num px-3 py-2">{n.status.dataset_count ?? "—"}</td>
                <td className="num px-3 py-2">{n.status.cpu_percent != null ? `${Math.round(n.status.cpu_percent)}%` : "—"} / {n.status.gpu ?? "—"}</td>
                <td className="num px-3 py-2">{n.status.version ?? "—"}</td>
                <td className="num px-3 py-2">{n.eps_budget ? `${num(n.eps_spent, 2)} / ${n.eps_budget}` : "DP off"}</td>
                <td className="px-3 py-2">
                  <div className="flex gap-1">
                    <Button size="sm" onClick={() => rotate.mutate(n.id)}>Rotate key</Button>
                    {n.active ? <Button size="sm" variant="ghost" onClick={() => confirm(`Deregister ${n.id}? It will be excluded from training.`) && deregister.mutate(n.id)}>Deregister</Button>
                      : <Button size="sm" onClick={() => activate.mutate(n.id)}>Re-activate</Button>}
                  </div>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
      <Modal open={open} onOpenChange={setOpen} title="Register a node">
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); register.mutate(); }}>
          <Field label="Node id" hint="lower-case letters, digits and dashes, e.g. hospital-d"><input className={inputCls} value={form.id} onChange={(e) => setForm({ ...form, id: e.target.value })} required /></Field>
          <Field label="Display name"><input className={inputCls} value={form.display_name} onChange={(e) => setForm({ ...form, display_name: e.target.value })} required /></Field>
          <Field label="Type"><select className={inputCls} value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}><option value="hospital">Hospital</option><option value="research">Research</option></select></Field>
          {register.isError && <ErrorState error={register.error} />}
          <Button variant="primary" type="submit" loading={register.isPending}>Register and issue key</Button>
        </form>
      </Modal>
    </div>
  );
}
