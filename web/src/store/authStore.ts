import { create } from "zustand"
import type { AuthUser } from "../api"

interface AuthState {
  user: AuthUser | null
  role: "admin" | "member" | ""
  authEnabled: boolean
  setAuth: (user: AuthUser | null, role?: "admin" | "member" | "", authEnabled?: boolean) => void
  clear: () => void
}

/** Small, non-persisted auth projection. The HttpOnly cookie is the source of
 *  truth; this store only drives which surfaces the UI is allowed to render. */
export const useAuthStore = create<AuthState>((set) => ({
  user: null,
  role: "",
  authEnabled: false,
  setAuth: (user, role, authEnabled = true) =>
    set({
      user,
      role: (role || (user?.role as "admin" | "member" | undefined) || "") as "admin" | "member" | "",
      authEnabled,
    }),
  clear: () => set({ user: null, role: "", authEnabled: true }),
}))
