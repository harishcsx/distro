import * as Dialog from "@radix-ui/react-dialog";
import clsx from "clsx";
import { AlertOctagon, AlertTriangle, CheckCircle2, CircleDashed, Info, Loader2, X } from "lucide-react";
import type { ButtonHTMLAttributes, ReactNode } from "react";

type Variant = "primary" | "secondary" | "ghost" | "danger";
export function Button({
  variant = "secondary",
  size = "md",
  className,
  loading,
  children,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "md" | "lg"; loading?: boolean }) {
  return (
    <button
      className={clsx(
        "inline-flex items-center justify-center gap-2 rounded-md font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50",
        size === "sm" && "min-h-[34px] px-3 text-sm",
        size === "md" && "min-h-[40px] px-4",
        size === "lg" && "min-h-[48px] px-5 text-[16px]",
        variant === "primary" && "bg-primary text-primary-fg hover:bg-primary-hover",
        variant === "secondary" && "border border-border bg-surface text-text hover:bg-surface-2",
        variant === "ghost" && "text-text hover:bg-surface-2",
        variant === "danger" && "bg-critical text-critical-fg hover:opacity-90",
        className,
      )}
      disabled={loading || rest.disabled}
      {...rest}
    >
      {loading && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

export function Card({ title, actions, children, className }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={clsx("rounded-lg border border-border bg-surface shadow-card", className)}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-3 border-b border-border px-4 py-3">
          <h2 className="text-[15px] font-semibold">{title}</h2>
          <div className="flex items-center gap-2">{actions}</div>
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-[22px] font-semibold leading-tight">{title}</h1>
        {subtitle && <p className="mt-1 text-muted">{subtitle}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-2">{actions}</div>
    </div>
  );
}

const TONE = { critical: "text-critical", warning: "text-warning-ink", normal: "text-normal-ink" } as const;

export function Stat({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: ReactNode; tone?: "critical" | "warning" | "normal" }) {
  return (
    <div className="rounded-lg border border-border bg-surface p-4">
      <div className="text-sm text-muted">{label}</div>
      <div className={clsx("num mt-1 text-[24px] font-semibold", tone && TONE[tone])}>{value}</div>
      {hint && <div className="mt-1 text-sm text-muted">{hint}</div>}
    </div>
  );
}

const SEV = {
  critical: { cls: "bg-critical-soft text-critical border-critical", Icon: AlertOctagon, text: "Critical" },
  urgent: { cls: "bg-warning-soft text-warning-ink border-warning", Icon: AlertTriangle, text: "Urgent" },
  routine: { cls: "bg-surface-2 text-muted border-border", Icon: CircleDashed, text: "Routine" },
  normal: { cls: "bg-normal-soft text-normal-ink border-normal", Icon: CheckCircle2, text: "No alert" },
} as const;

/** Severity is always colour + icon + text (never colour alone). */
export function Severity({ level, label }: { level: keyof typeof SEV; label?: string }) {
  const s = SEV[level];
  return (
    <span className={clsx("inline-flex items-center gap-1 rounded border px-2 py-0.5 text-sm font-medium", s.cls)}>
      <s.Icon className="h-4 w-4" aria-hidden />
      {label ?? s.text}
    </span>
  );
}

export function Badge({ children, tone = "neutral", className }: { children: ReactNode; tone?: "neutral" | "primary" | "critical" | "warning" | "normal"; className?: string }) {
  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1 rounded px-2 py-0.5 text-[13px] font-medium",
        tone === "neutral" && "bg-surface-2 text-muted",
        tone === "primary" && "bg-primary-soft text-primary",
        tone === "critical" && "bg-critical-soft text-critical",
        tone === "warning" && "bg-warning-soft text-warning-ink",
        tone === "normal" && "bg-normal-soft text-normal-ink",
        className,
      )}
    >
      {children}
    </span>
  );
}

export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="num rounded border border-border bg-surface-2 px-1.5 py-0.5 text-[12px]">{children}</kbd>;
}

export function Loading({ what = "Loading" }: { what?: string }) {
  return (
    <div role="status" className="flex items-center gap-2 p-6 text-muted">
      <Loader2 className="h-5 w-5 animate-spin" aria-hidden /> {what}…
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-lg border border-dashed border-border p-8 text-center">
      <Info className="h-6 w-6 text-muted" aria-hidden />
      <div className="font-medium">{title}</div>
      {children && <div className="max-w-md text-muted">{children}</div>}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const msg = error instanceof Error ? error.message : String(error);
  return (
    <div role="alert" className="flex items-start gap-3 rounded-lg border border-critical bg-critical-soft p-4 text-critical">
      <AlertOctagon className="mt-0.5 h-5 w-5 shrink-0" aria-hidden />
      <div className="flex-1">
        <div className="font-medium">Something went wrong</div>
        <div className="text-text">{msg}</div>
      </div>
      {onRetry && (
        <Button size="sm" onClick={onRetry}>
          Retry
        </Button>
      )}
    </div>
  );
}

export function Modal({
  open,
  onOpenChange,
  title,
  children,
  wide,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  title: string;
  children: ReactNode;
  wide?: boolean;
}) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-black/50" />
        <Dialog.Content
          // Radix focuses the first focusable element (the close button), so
          // Enter would dismiss the dialog. Honour an explicit autoFocus target
          // instead, e.g. "Confirm sign-off", for keyboard-only reading.
          onOpenAutoFocus={(e) => {
            const target = (e.currentTarget as HTMLElement | null)?.querySelector<HTMLElement>("[data-autofocus]");
            if (target) {
              e.preventDefault();
              target.focus();
            }
          }}
          className={clsx(
            "fixed left-1/2 top-1/2 z-50 max-h-[90vh] w-[92vw] -translate-x-1/2 -translate-y-1/2 overflow-auto rounded-lg border border-border bg-surface p-5 text-text",
            wide ? "max-w-3xl" : "max-w-lg",
          )}
        >
          <div className="mb-4 flex items-center justify-between">
            <Dialog.Title className="text-[18px] font-semibold">{title}</Dialog.Title>
            <Dialog.Close asChild>
              <button className="rounded p-2 hover:bg-surface-2" aria-label="Close">
                <X className="h-5 w-5" />
              </button>
            </Dialog.Close>
          </div>
          <Dialog.Description className="sr-only">{title}</Dialog.Description>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="flex flex-col gap-1">
      <span className="text-sm font-medium">{label}</span>
      {children}
      {hint && <span className="text-sm text-muted">{hint}</span>}
    </label>
  );
}

export const inputCls =
  "min-h-[40px] rounded-md border border-border bg-surface px-3 text-text placeholder:text-muted focus:border-primary";

export function Table({ head, children, empty }: { head: ReactNode[]; children: ReactNode; empty?: boolean }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-left text-[14px]">
        <thead>
          <tr className="border-b border-border text-muted">
            {head.map((h, i) => (
              <th key={i} className="px-3 py-2 font-medium">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="[&>tr]:border-b [&>tr]:border-border">{children}</tbody>
      </table>
      {empty && <div className="p-4 text-center text-muted">Nothing to show yet.</div>}
    </div>
  );
}

export function Notice({ className }: { className?: string }) {
  return (
    <p className={clsx("text-[13px] text-muted", className)} role="note">
      RadioFed is a clinical decision-support tool. Final diagnosis rests with a qualified clinician.
    </p>
  );
}

export function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <label className="inline-flex min-h-[40px] cursor-pointer items-center gap-2">
      <input type="checkbox" className="h-5 w-5 accent-[var(--primary)]" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span>{label}</span>
    </label>
  );
}
