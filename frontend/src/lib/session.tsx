import { createContext, useContext } from "react";
import type { Me } from "../api/types";

export type SessionValue = { me: Me; reload: () => Promise<void>; signOut: () => Promise<void> };
export const SessionContext = createContext<SessionValue | null>(null);

export function useSession(): SessionValue {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSession outside a signed-in screen");
  return value;
}

export function useCan(): (permission: string) => boolean {
  const { me } = useSession();
  return (permission: string) => me.permissions.includes(permission);
}
