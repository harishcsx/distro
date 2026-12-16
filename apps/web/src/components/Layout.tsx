import clsx from "clsx";
import {
  Activity, BarChart3, Bell, Boxes, ClipboardList, FileSearch, FlaskConical, GitCompare, LayoutDashboard, LogOut,
  Network, ScrollText, ShieldAlert, ShieldCheck, SlidersHorizontal, Upload, UserCog, Waves,
} from "lucide-react";
import type { ReactNode } from "react";
import { NavLink, useNavigate, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useAuth } from "@/lib/auth";
import { api } from "@/lib/api";
import { nodeName, ROLE_LABEL, type Role } from "@/lib/nodes";
import { Notice } from "./ui";

type Item = { to: string; label: string; Icon: typeof Activity };
const NAV: Record<Role, Item[]> = {
  doctor: [
    { to: "/worklist", label: "Worklist", Icon: ClipboardList },
    { to: "/upload", label: "Upload study", Icon: Upload },
  ],
  hospital_admin: [
    { to: "/hadmin", label: "Local training", Icon: LayoutDashboard },
    { to: "/hadmin/privacy", label: "Privacy verification", Icon: ShieldCheck },
    { to: "/hadmin/outliers", label: "Outliers & errors", Icon: FileSearch },
    { to: "/hadmin/audit", label: "Audit log", Icon: ScrollText },
  ],
  platform_admin: [
    { to: "/admin", label: "Network map", Icon: Network },
    { to: "/admin/nodes", label: "Nodes", Icon: Boxes },
    { to: "/admin/training", label: "Training control", Icon: Activity },
    { to: "/admin/security", label: "Rogue node detection", Icon: ShieldAlert },
    { to: "/admin/drift", label: "Drift monitoring", Icon: Waves },
    { to: "/admin/registry", label: "Model registry", Icon: GitCompare },
    { to: "/admin/finetune", label: "Fine-tuning", Icon: SlidersHorizontal },
    { to: "/admin/alerts", label: "Alerts", Icon: Bell },
    { to: "/admin/audit", label: "Audit log", Icon: ScrollText },
  ],
  researcher: [
    { to: "/research", label: "Global evaluation", Icon: BarChart3 },
    { to: "/research/xai", label: "XAI sanity checks", Icon: FlaskConical },
    { to: "/research/fairness", label: "Fairness slices", Icon: UserCog },
    { to: "/research/experiments", label: "Experiments", Icon: GitCompare },
  ],
};

export function Layout({ children, dark }: { children: ReactNode; dark?: boolean }) {
  const { user, node, logout } = useAuth();
  const nav = useNavigate();
  const [params] = useSearchParams();
  const bare = params.get("mode") === "emergency"; // emergency mode: image + top findings only
  const info = useQuery({
    queryKey: ["me"],
    queryFn: () => api<{ model_version?: string; node_display_name?: string }>("/api/auth/me"),
    refetchInterval: 30_000,
  });
  if (!user || !node) return null;
  const version = info.data?.model_version;
  return (
    <div className={clsx("flex h-full", dark && "dark")}>
      <aside className={clsx("w-60 shrink-0 flex-col border-r border-border bg-surface text-text", bare ? "hidden" : "flex")}>
        <div className="flex items-center gap-2 border-b border-border px-4 py-4">
          <div className="grid h-8 w-8 place-items-center rounded bg-primary text-[13px] font-bold text-primary-fg">RF</div>
          <div>
            <div className="font-semibold leading-tight">RadioFed</div>
            <div className="text-[12px] text-muted">by Irynt</div>
          </div>
        </div>
        <nav className="flex-1 space-y-1 p-2" aria-label="Main">
          {NAV[user.role].map(({ to, label, Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to.split("/").length <= 2}
              className={({ isActive }) =>
                clsx(
                  "flex min-h-[40px] items-center gap-3 rounded-md px-3 no-underline",
                  isActive ? "bg-primary-soft font-medium text-primary" : "text-text hover:bg-surface-2",
                )
              }
            >
              <Icon className="h-[18px] w-[18px]" aria-hidden />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="border-t border-border p-3">
          <Notice />
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col bg-bg text-text">
        <header className={clsx("h-14 shrink-0 items-center justify-between gap-4 border-b border-border bg-surface px-5", bare ? "hidden" : "flex")}>
          <div className="flex items-center gap-3">
            <span className="font-semibold">{nodeName(node)}</span>
            <span className="rounded bg-surface-2 px-2 py-0.5 text-[13px] text-muted">{ROLE_LABEL[user.role]}</span>
          </div>
          <div className="flex items-center gap-4">
            {version && (
              <span className="text-[13px] text-muted">
                Model <span className="num text-text">{version}</span>
              </span>
            )}
            <span className="text-[14px]">{user.display_name}</span>
            <button
              className="inline-flex min-h-[40px] items-center gap-2 rounded-md px-3 hover:bg-surface-2"
              onClick={() => {
                logout();
                nav("/login");
              }}
            >
              <LogOut className="h-4 w-4" aria-hidden /> Sign out
            </button>
          </div>
        </header>
        <main className="min-h-0 flex-1 overflow-auto">{children}</main>
      </div>
    </div>
  );
}
