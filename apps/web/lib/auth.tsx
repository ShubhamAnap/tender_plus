"use client";

import type { TokenOut, UserOut } from "@tenderpulse/api-client";
import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, onSessionExpired, refreshSession, setAccessToken } from "./api";
import { setNumberMode } from "./format";

type Status = "loading" | "authenticated" | "anonymous";

interface AuthCtx {
  user: UserOut | null;
  status: Status;
  login: (email: string, password: string, remember: boolean) => Promise<void>;
  logout: () => Promise<void>;
  setUser: (u: UserOut) => void;
  can: (...roles: string[]) => boolean;
}

const Ctx = createContext<AuthCtx | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUserState] = useState<UserOut | null>(null);
  const [status, setStatus] = useState<Status>("loading");
  const router = useRouter();
  const qc = useQueryClient();

  const setUser = useCallback((u: UserOut) => {
    setUserState(u);
    const mode = (u.preferences as Record<string, unknown>)?.number_format === "million" ? "million" : "lakh";
    setNumberMode(mode);
  }, []);

  useEffect(() => {
    let alive = true;
    refreshSession()
      .then((d) => {
        if (!alive) return;
        if (d) {
          setUser(d.user);
          setStatus("authenticated");
        } else setStatus("anonymous");
      })
      .catch(() => alive && setStatus("anonymous"));
    return () => {
      alive = false;
    };
  }, [setUser]);

  useEffect(
    () =>
      onSessionExpired(() => {
        setAccessToken(null);
        setUserState(null);
        setStatus("anonymous");
      }),
    [],
  );

  const login = useCallback(
    async (email: string, password: string, remember: boolean) => {
      const d = await api.post<TokenOut>("/auth/login", { email, password, remember_me: remember });
      setAccessToken(d.access_token);
      setUser(d.user);
      setStatus("authenticated");
    },
    [setUser],
  );

  const logout = useCallback(async () => {
    try {
      await api.post("/auth/logout");
    } finally {
      setAccessToken(null);
      setUserState(null);
      setStatus("anonymous");
      qc.clear();
      router.replace("/login");
    }
  }, [qc, router]);

  const value = useMemo<AuthCtx>(
    () => ({ user, status, login, logout, setUser, can: (...roles) => !!user && roles.includes(user.role) }),
    [user, status, login, logout, setUser],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth() {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAuth outside AuthProvider");
  return v;
}

/** Editors can change working data; viewers are read-only. */
export function useCanEdit() {
  const { can } = useAuth();
  return can("admin", "manager", "analyst");
}
