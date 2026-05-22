"use client";

import React, { createContext, useContext, useEffect, useState, useCallback, ReactNode } from "react";
import { useRouter, usePathname } from "next/navigation";
import {
  login as apiLogin,
  logout as apiLogout,
  getMe,
  getRefreshToken,
  hasPermission as has,
  CurrentUser,
  Permission,
} from "@/lib/auth";

interface AuthState {
  user: CurrentUser | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  reload: () => Promise<void>;
  hasPermission: (perm: Permission) => boolean;
}

const AuthContext = createContext<AuthState | undefined>(undefined);

const PUBLIC_PATHS = new Set(["/login"]);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [loading, setLoading] = useState(true);
  const router = useRouter();
  const pathname = usePathname();

  const reload = useCallback(async () => {
    const rt = getRefreshToken();
    if (!rt) {
      setUser(null);
      setLoading(false);
      return;
    }
    const me = await getMe();
    setUser(me);
    setLoading(false);
  }, []);

  useEffect(() => {
    reload();
  }, [reload]);

  // Si no hay sesion y la ruta no es publica, redirigir a /login
  useEffect(() => {
    if (loading) return;
    const isPublic = PUBLIC_PATHS.has(pathname);
    if (!user && !isPublic) {
      router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    }
  }, [user, loading, pathname, router]);

  const login = useCallback(async (email: string, password: string) => {
    await apiLogin(email, password);
    const me = await getMe();
    setUser(me);
  }, []);

  const logout = useCallback(async () => {
    await apiLogout();
    setUser(null);
    router.replace("/login");
  }, [router]);

  const hasPermission = useCallback((perm: Permission) => has(user, perm), [user]);

  return (
    <AuthContext.Provider value={{ user, loading, login, logout, reload, hasPermission }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth debe usarse dentro de <AuthProvider>");
  return ctx;
}

export function RequirePermission({ perm, children, fallback }: { perm: Permission; children: ReactNode; fallback?: ReactNode }) {
  const { hasPermission, loading } = useAuth();
  if (loading) return null;
  if (!hasPermission(perm)) {
    return (
      <>{fallback || (
        <div className="p-6 text-center text-sm text-gray-500">
          No tienes permiso <code className="px-1 bg-gray-100 rounded">{perm}</code> para ver esta secci&oacute;n.
        </div>
      )}</>
    );
  }
  return <>{children}</>;
}
