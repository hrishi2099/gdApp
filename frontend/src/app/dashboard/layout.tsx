"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

import { useAuth } from "@/lib/auth";

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  const { user, loading, logout } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!loading && !user) router.replace("/login");
  }, [user, loading, router]);

  if (loading || !user) return <div className="auth-wrap">Loading…</div>;

  return (
    <>
      <div className="topbar">
        <h1>gdApp · Ground Disturbance Monitor</h1>
        <div className="row">
          <span className="muted">
            {user.email} · {user.role}
          </span>
          <button
            onClick={() => {
              logout();
              router.replace("/login");
            }}
          >
            Sign out
          </button>
        </div>
      </div>
      {children}
    </>
  );
}
