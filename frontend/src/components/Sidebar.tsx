"use client";

import { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuth } from "@/contexts/AuthContext";
import {
  IconDashboard, IconPayments, IconSettings, IconUsers, IconShield,
  IconAudit, IconLogout, IconChevronDown, IconMenu,
} from "@/components/Icons";

interface NavItem {
  href: string;
  label: string;
  icon: React.ComponentType<any>;
  perm?: string;
  group?: string;
}

const ITEMS: NavItem[] = [
  { href: "/", label: "Dashboard", icon: IconDashboard, perm: "conciliation:history:read" },
  { href: "/pagos", label: "Conciliación de Pagos", icon: IconPayments, perm: "payments:view" },
  { href: "/config", label: "Reglas y fuentes", icon: IconSettings, perm: "rules:read" },
];

const ADMIN_ITEMS: NavItem[] = [
  { href: "/admin/usuarios", label: "Usuarios", icon: IconUsers, perm: "auth:users:read" },
  { href: "/admin/roles", label: "Roles & permisos", icon: IconShield, perm: "auth:roles:read" },
  { href: "/admin/audit", label: "Auditoría", icon: IconAudit, perm: "auth:audit:read" },
];

export default function Sidebar() {
  const { user, logout, hasPermission } = useAuth();
  const pathname = usePathname();
  const [mobileOpen, setMobileOpen] = useState(false);

  if (pathname === "/login") return null;

  const visible = (items: NavItem[]) => items.filter((i) => !i.perm || hasPermission(i.perm));
  const navMain = visible(ITEMS);
  const navAdmin = visible(ADMIN_ITEMS);

  return (
    <>
      {/* Trigger mobile */}
      <button
        onClick={() => setMobileOpen(true)}
        className="lg:hidden fixed top-4 left-4 z-30 p-2 rounded-lg bg-white border border-slate-200 shadow-sm"
        aria-label="Abrir menú"
      >
        <IconMenu size={20} />
      </button>

      {/* Overlay mobile */}
      {mobileOpen && (
        <div className="lg:hidden fixed inset-0 bg-black/40 z-40 animate-fade-in" onClick={() => setMobileOpen(false)} />
      )}

      <aside
        className={`fixed lg:sticky top-0 left-0 h-screen w-64 z-50 flex flex-col text-slate-200
          transition-transform duration-200 lg:translate-x-0
          ${mobileOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"}`}
        style={{ background: "linear-gradient(180deg, #0f172a 0%, #1e293b 100%)" }}
      >
        {/* Brand */}
        <div className="px-5 py-5 flex items-center gap-3 border-b border-slate-700/50">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-blue-500 to-indigo-600 flex items-center justify-center text-white font-bold shadow-lg">
            A
          </div>
          <div className="leading-tight">
            <div className="text-white font-semibold text-sm">Alocredit</div>
            <div className="text-slate-400 text-xs">Central de Conciliaciones</div>
          </div>
        </div>

        {/* Nav */}
        <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-1">
          {navMain.length > 0 && (
            <>
              <SectionLabel>Operación</SectionLabel>
              {navMain.map((it) => (
                <NavLink key={it.href} item={it} active={pathname === it.href} onNavigate={() => setMobileOpen(false)} />
              ))}
            </>
          )}

          {navAdmin.length > 0 && (
            <>
              <SectionLabel className="mt-6">Administración</SectionLabel>
              {navAdmin.map((it) => (
                <NavLink key={it.href} item={it} active={pathname === it.href} onNavigate={() => setMobileOpen(false)} />
              ))}
            </>
          )}
        </nav>

        {/* User card */}
        {user && (
          <div className="px-3 py-3 border-t border-slate-700/50">
            <details className="group">
              <summary className="list-none cursor-pointer flex items-center gap-3 px-2 py-2 rounded-lg hover:bg-slate-700/40">
                <div className="w-9 h-9 rounded-full bg-gradient-to-br from-indigo-500 to-purple-600 flex items-center justify-center text-white font-semibold text-sm shadow">
                  {(user.full_name || user.email)[0]?.toUpperCase()}
                </div>
                <div className="flex-1 min-w-0">
                  <div className="text-white text-sm font-medium truncate">{user.full_name}</div>
                  <div className="text-slate-400 text-xs truncate">{user.role_name}</div>
                </div>
                <IconChevronDown size={14} className="text-slate-400 group-open:rotate-180 transition" />
              </summary>
              <div className="mt-2 ml-1 space-y-0.5">
                <div className="px-2 py-1.5 text-xs text-slate-400 truncate">{user.email}</div>
                <button
                  onClick={logout}
                  className="w-full flex items-center gap-2 px-2 py-1.5 rounded-md text-slate-300 hover:bg-slate-700/50 text-sm"
                >
                  <IconLogout size={15} />
                  Cerrar sesión
                </button>
              </div>
            </details>
          </div>
        )}
      </aside>
    </>
  );
}

function NavLink({ item, active, onNavigate }: { item: NavItem; active: boolean; onNavigate: () => void }) {
  const Icon = item.icon;
  return (
    <Link href={item.href} onClick={onNavigate} className={`sidebar-link ${active ? "active" : ""}`}>
      <Icon size={18} />
      <span>{item.label}</span>
    </Link>
  );
}

function SectionLabel({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <div className={`px-3 py-1.5 text-[10.5px] font-semibold uppercase tracking-wider text-slate-500 ${className || ""}`}>
      {children}
    </div>
  );
}
