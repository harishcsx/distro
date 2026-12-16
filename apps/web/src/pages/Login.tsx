import { useState } from "react";
import { useNavigate } from "react-router-dom";
import clsx from "clsx";
import { login } from "@/lib/api";
import { NODES, type NodeId } from "@/lib/nodes";
import { Button, ErrorState, Field, inputCls, Notice } from "@/components/ui";

const HOME: Record<string, string> = { doctor: "/worklist", hospital_admin: "/hadmin", platform_admin: "/admin", researcher: "/research" };

export default function Login() {
  const [node, setNode] = useState<NodeId>("hospital-a");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const nav = useNavigate();

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      const user = await login(node, username.trim(), password);
      nav(HOME[user.role] ?? "/");
    } catch (ex) {
      setErr(ex);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-full items-center justify-center bg-bg p-6">
      <div className="w-full max-w-[560px]">
        <div className="mb-6 flex items-center gap-3">
          <div className="grid h-10 w-10 place-items-center rounded bg-primary font-bold text-primary-fg">RF</div>
          <div>
            <h1 className="text-[22px] font-semibold">RadioFed</h1>
            <p className="text-muted">Federated, explainable chest X-ray decision support</p>
          </div>
        </div>
        <form onSubmit={submit} className="space-y-5 rounded-lg border border-border bg-surface p-6 shadow-card">
          <fieldset>
            <legend className="mb-2 text-sm font-medium">Sign in to node</legend>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2" role="radiogroup">
              {NODES.map((n) => (
                <label
                  key={n.id}
                  className={clsx(
                    "flex min-h-[56px] cursor-pointer flex-col justify-center rounded-md border px-3 py-2 has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-primary",
                    node === n.id ? "border-primary bg-primary-soft" : "border-border hover:bg-surface-2",
                  )}
                >
                  <input type="radio" name="node" value={n.id} checked={node === n.id} onChange={() => setNode(n.id)} className="sr-only" />
                  <span className="font-medium">{n.name}</span>
                  <span className="text-[13px] text-muted">{n.kind}</span>
                </label>
              ))}
            </div>
          </fieldset>
          <Field label="Username" hint={`Demo users: ${NODES.find((n) => n.id === node)?.hint}`}>
            <input className={inputCls} value={username} onChange={(e) => setUsername(e.target.value)} autoFocus autoComplete="username" required name="username" />
          </Field>
          <Field label="Password">
            <input className={inputCls} type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required name="password" />
          </Field>
          {err != null && <ErrorState error={err} />}
          <Button type="submit" variant="primary" size="lg" className="w-full" loading={busy}>
            Sign in
          </Button>
        </form>
        <Notice className="mt-4 text-center" />
      </div>
    </div>
  );
}
