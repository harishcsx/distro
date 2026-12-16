import { useQuery } from "@tanstack/react-query";
import { ShieldCheck, ShieldX } from "lucide-react";
import { api } from "@/lib/api";
import { time } from "@/lib/format";
import { Badge, Card, Empty, ErrorState, Loading, PageHeader, Table } from "@/components/ui";

interface Entry { id: number; ts: string; actor: string; role: string; action: string; target: string; details: Record<string, unknown>; hash: string }

export default function AuditPage({ scope }: { scope: "node" | "aggregator" }) {
  const q = useQuery({
    queryKey: ["audit", scope],
    queryFn: () => api<{ chain_valid: boolean; entries: Entry[] }>(scope === "node" ? "/api/admin/audit" : "/api/audit"),
    refetchInterval: 15000,
  });
  return (
    <div className="p-6">
      <PageHeader
        title="Audit log"
        subtitle="Append-only and hash-chained: editing or deleting any past entry breaks the chain."
        actions={
          q.data &&
          (q.data.chain_valid ? (
            <Badge tone="normal"><ShieldCheck className="h-4 w-4" />Chain verified</Badge>
          ) : (
            <Badge tone="critical"><ShieldX className="h-4 w-4" />Chain broken: investigate</Badge>
          ))
        }
      />
      <Card>
        {q.isLoading && <Loading />}
        {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
        {q.data && q.data.entries.length === 0 && <Empty title="No audit entries yet" />}
        {q.data && q.data.entries.length > 0 && (
          <Table head={["Time", "Actor", "Action", "Target", "Details", "Hash"]}>
            {q.data.entries.map((e) => (
              <tr key={e.id}>
                <td className="whitespace-nowrap px-3 py-2">{time(e.ts)}</td>
                <td className="px-3 py-2">{e.actor} <span className="text-muted">({e.role})</span></td>
                <td className="px-3 py-2 font-medium">{e.action.replace(/_/g, " ")}</td>
                <td className="num px-3 py-2">{e.target}</td>
                <td className="max-w-[360px] truncate px-3 py-2 text-muted" title={JSON.stringify(e.details)}>{Object.keys(e.details).length ? JSON.stringify(e.details) : "—"}</td>
                <td className="num px-3 py-2 text-muted">{e.hash.slice(0, 10)}</td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </div>
  );
}
