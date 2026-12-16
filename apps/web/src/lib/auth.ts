import { create } from "zustand";
import { persist, createJSONStorage } from "zustand/middleware";
import type { NodeId, Role } from "./nodes";

export interface User {
  username: string;
  role: Role;
  node_id: NodeId;
  display_name: string;
}

interface AuthState {
  node: NodeId | null;
  access: string | null;
  refresh: string | null;
  user: User | null;
  setSession: (node: NodeId, access: string, refresh: string, user: User) => void;
  setAccess: (access: string, refresh: string) => void;
  logout: () => void;
}

// sessionStorage: a shared ward computer forgets the session when the tab closes.
export const useAuth = create<AuthState>()(
  persist(
    (set) => ({
      node: null,
      access: null,
      refresh: null,
      user: null,
      setSession: (node, access, refresh, user) => set({ node, access, refresh, user }),
      setAccess: (access, refresh) => set({ access, refresh }),
      logout: () => set({ node: null, access: null, refresh: null, user: null }),
    }),
    { name: "radiofed-auth", storage: createJSONStorage(() => sessionStorage) },
  ),
);
