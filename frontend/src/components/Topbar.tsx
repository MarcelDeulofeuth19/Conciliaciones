"use client";

import { usePathname } from "next/navigation";
import { useAuth } from "@/contexts/AuthContext";

const PAGE_TITLES: Record<string, { title: string; subtitle?: string }> = {
  "/": { title: "Dashboard", subtitle: "Vista general del sistema de conciliaciones" },
  "/pagos": { title: "Conciliación de Pagos", subtitle: "Cruza tus bases internas con los archivos de corresponsales" },
  "/config": { title: "Configuración", subtitle: "Reglas de conciliación y fuentes de datos" },
  "/admin/usuarios": { title: "Usuarios", subtitle: "Gestión de usuarios y accesos" },
  "/admin/roles": { title: "Roles & Permisos", subtitle: "Define qué puede hacer cada perfil" },
  "/admin/audit": { title: "Auditoría", subtitle: "Registro de actividad del sistema" },
};

export default function Topbar() {
  const pathname = usePathname();
  const { user } = useAuth();

  if (pathname === "/login") return null;

  const info = PAGE_TITLES[pathname] || { title: pathname, subtitle: "" };

  return (
    <header className="sticky top-0 z-20 bg-white/80 backdrop-blur border-b border-slate-200">
      <div className="px-5 lg:px-8 py-4 flex items-center justify-between gap-4">
        <div className="ml-12 lg:ml-0 min-w-0">
          <h1 className="text-lg lg:text-xl font-semibold text-slate-900 leading-tight truncate">{info.title}</h1>
          {info.subtitle && (
            <p className="text-xs lg:text-sm text-slate-500 mt-0.5 truncate">{info.subtitle}</p>
          )}
        </div>

        <div className="hidden sm:flex items-center gap-3 text-xs text-slate-500">
          <span className="hidden md:inline">
            {new Date().toLocaleDateString("es-CO", { weekday: "long", year: "numeric", month: "long", day: "numeric" })}
          </span>
          {user && (
            <span className="badge badge-info">
              {user.role_name}
            </span>
          )}
        </div>
      </div>
    </header>
  );
}
