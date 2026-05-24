"use client";

import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

import { apiFetch, clearTokens, getAccess, setTokens } from "./api";
import type { Tokens, User } from "./types";

interface RegisterPayload {
  organization_name: string;
  email: string;
  password: string;
  full_name: string;
}

interface AuthContextValue {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (payload: RegisterPayload) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    (async () => {
      if (getAccess()) {
        try {
          setUser(await apiFetch<User>("/auth/me"));
        } catch {
          clearTokens();
        }
      }
      setLoading(false);
    })();
  }, []);

  const login = async (email: string, password: string) => {
    const tokens = await apiFetch<Tokens>("/auth/login", {
      method: "POST",
      body: { email, password },
      auth: false,
    });
    setTokens(tokens);
    setUser(await apiFetch<User>("/auth/me"));
  };

  const register = async (payload: RegisterPayload) => {
    const tokens = await apiFetch<Tokens>("/auth/register", {
      method: "POST",
      body: payload,
      auth: false,
    });
    setTokens(tokens);
    setUser(await apiFetch<User>("/auth/me"));
  };

  const logout = () => {
    clearTokens();
    setUser(null);
  };

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
