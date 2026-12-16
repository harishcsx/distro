export type NodeId = "aggregator" | "hospital-a" | "hospital-b" | "hospital-c" | "research-institute";
export type Role = "platform_admin" | "hospital_admin" | "doctor" | "researcher";

export const NODES: { id: NodeId; name: string; kind: string; hint: string }[] = [
  { id: "hospital-a", name: "Hospital A", kind: "Large urban hospital", hint: "doctor.a / admin.a" },
  { id: "hospital-b", name: "Hospital B", kind: "Mid-size hospital", hint: "doctor.b / admin.b" },
  { id: "hospital-c", name: "Hospital C", kind: "Small rural hospital", hint: "doctor.c / admin.c" },
  { id: "research-institute", name: "Research Institute", kind: "Research node", hint: "researcher" },
  { id: "aggregator", name: "Irynt aggregator", kind: "Network operator", hint: "admin" },
];

export const nodeName = (id: string) => NODES.find((n) => n.id === id)?.name ?? id;

export const ROLE_LABEL: Record<Role, string> = {
  platform_admin: "Platform admin",
  hospital_admin: "Hospital admin",
  doctor: "Doctor",
  researcher: "Researcher",
};
