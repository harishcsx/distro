import { Kbd, Modal } from "@/components/ui";

const KEYS: [string, string][] = [
  ["J / K", "Next / previous study"],
  ["Enter", "Open selected study (worklist)"],
  ["H", "Heatmap on / off"],
  ["1–9", "Select finding (switches the heatmap)"],
  ["A", "Agree with selected finding"],
  ["D", "Disagree with selected finding"],
  ["M", "Add a missing finding"],
  ["S", "Sign off (confirm with Enter)"],
  ["E", "Emergency mode on / off"],
  ["C", "Contour mode on / off"],
  ["F", "Flag study"],
  ["+ / − / 0", "Zoom in / out / reset view"],
  ["W", "Cycle window/level preset"],
  ["Esc", "Close dialog / back to worklist"],
  ["?", "This help"],
];

export function ShortcutHelp({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  return (
    <Modal open={open} onOpenChange={onOpenChange} title="Keyboard shortcuts">
      <table className="w-full">
        <tbody>
          {KEYS.map(([k, v]) => (
            <tr key={k} className="border-b border-border last:border-0">
              <td className="py-2 pr-4">
                <Kbd>{k}</Kbd>
              </td>
              <td className="py-2">{v}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Modal>
  );
}
