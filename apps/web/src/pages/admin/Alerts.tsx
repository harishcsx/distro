import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, post } from "@/lib/api";
import { time } from "@/lib/format";
import { Badge, Button, Card, Empty, ErrorState, Loading, PageHeader, Table, Toggle } from "@/components/ui";

type Alert = { id: number; ts: string; kind: string; severity: string; node_id: string; message: string; acknowledged: boolean };

export default function Alerts() {
  const qc = useQueryClient();
  const [all, setAll] = useState(false);
  const q = useQuery({ queryKey: ["alerts", all], queryFn: () => api<Alert[]>(`/api/alerts?include_ack=${all}`), refetchInterval: 8000 });
  const ack = useMutation({ mutationFn: (id: number) => post(`/api/alerts/${id}/ack`), onSuccess: () => qc.invalidateQueries({ queryKey: ["alerts"] }) });
  return (
    <div className="space-y-5 p-6">
      <PageHeader title="Alerts" subtitle="Rogue updates, drift, privacy budget and node health." actions={<Toggle checked={all} onChange={setAll} label="Show acknowledged" />} />
      <Card>
        {q.isLoading && <Loading />}
        {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
        {q.data?.length === 0 && <Empty title="No open alerts">The network looks healthy.</Empty>}
        {!!q.data?.length && (
          <Table head={["Time", "Severity", "Type", "Node", "Message", ""]}>
            {q.data.map((a) => (
              <tr key={a.id}>
                <td className="whitespace-nowrap px-3 py-2">{time(a.ts)}</td>
                <td className="px-3 py-2"><Badge tone={a.severity === "critical" ? "critical" : a.severity === "warning" ? "warning" : "neutral"}>{a.severity}</Badge></td>
                <td className="px-3 py-2">{a.kind}</td>
                <td className="px-3 py-2">{a.node_id}</td>
                <td className="px-3 py-2">{a.message}</td>
                <td className="px-3 py-2">{!a.acknowledged && <Button size="sm" onClick={() => ack.mutate(a.id)}>Acknowledge</Button>}</td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </div>
  );
}
