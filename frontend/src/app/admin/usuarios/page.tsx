"use client";

import { useEffect, useState, FormEvent } from "react";
import { authFetch } from "@/lib/auth";
import { RequirePermission } from "@/contexts/AuthContext";
import { IconPlus, IconEdit, IconKey, IconX, IconUsers, IconSearch } from "@/components/Icons";

const API = process.env.NEXT_PUBLIC_API_URL || "";

interface UserRow {
  id: number; email: string; full_name: string; is_active: boolean;
  role_id: number; role_name: string | null;
  created_at: string; last_login_at: string | null;
}
interface RoleOpt { id: number; name: string; description: string | null; }

export default function UsersPage() {
  return (
    <RequirePermission perm="auth:users:read">
      <UsersInner />
    </RequirePermission>
  );
}

function UsersInner() {
  const [users, setUsers] = useState<UserRow[]>([]);
  const [roles, setRoles] = useState<RoleOpt[]>([]);
  const [loading, setLoading] = useState(true);
  const [showCreate, setShowCreate] = useState(false);
  const [editing, setEditing] = useState<UserRow | null>(null);
  const [resetTarget, setResetTarget] = useState<UserRow | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");

  const reload = async () => {
    setLoading(true);
    try {
      const [uRes, rRes] = await Promise.all([
        authFetch(`${API}/api/v1/auth/users?page=1&size=200`),
        authFetch(`${API}/api/v1/auth/roles`),
      ]);
      if (uRes.ok) { const data = await uRes.json(); setUsers(data.items || []); }
      if (rRes.ok) setRoles((await rRes.json()) as RoleOpt[]);
    } finally { setLoading(false); }
  };
  useEffect(() => { reload(); }, []);

  const onCreate = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setError(null);
    const fd = new FormData(e.currentTarget);
    const body = {
      email: fd.get("email") as string,
      full_name: fd.get("full_name") as string,
      password: fd.get("password") as string,
      role_id: Number(fd.get("role_id")),
      is_active: true,
    };
    const res = await authFetch(`${API}/api/v1/auth/users`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    if (!res.ok) {
      const j = await res.json().catch(() => ({}));
      setError(j?.detail?.message || JSON.stringify(j?.detail) || "Error al crear");
      return;
    }
    setShowCreate(false); reload();
  };

  const onUpdate = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!editing) return;
    const fd = new FormData(e.currentTarget);
    const body = {
      full_name: fd.get("full_name") as string,
      role_id: Number(fd.get("role_id")),
      is_active: fd.get("is_active") === "on",
    };
    const res = await authFetch(`${API}/api/v1/auth/users/${editing.id}`, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    if (res.ok) { setEditing(null); reload(); }
  };

  const onResetPassword = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!resetTarget) return;
    const fd = new FormData(e.currentTarget);
    const res = await authFetch(`${API}/api/v1/auth/users/${resetTarget.id}/reset-password`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ new_password: fd.get("new_password") }),
    });
    if (res.ok) setResetTarget(null);
  };

  const filtered = users.filter((u) => {
    if (!search) return true;
    const s = search.toLowerCase();
    return u.email.toLowerCase().includes(s) || u.full_name.toLowerCase().includes(s) || (u.role_name || "").toLowerCase().includes(s);
  });

  const activos = users.filter(u => u.is_active).length;
  const inactivos = users.length - activos;

  return (
    <div className="p-5 lg:p-8 space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <MiniMetric label="Total usuarios" value={users.length} icon={<IconUsers size={18} />} color="blue" />
        <MiniMetric label="Activos" value={activos} icon={<IconUsers size={18} />} color="emerald" />
        <MiniMetric label="Inactivos" value={inactivos} icon={<IconUsers size={18} />} color="slate" />
      </div>

      <div className="card overflow-hidden">
        <div className="px-5 py-3 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3">
          <div className="relative max-w-sm flex-1 min-w-[200px]">
            <IconSearch size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Buscar por nombre, correo o rol..."
              className="input pl-9 py-1.5 text-sm"
            />
          </div>
          <RequirePermission perm="auth:users:write" fallback={null}>
            <button onClick={() => setShowCreate(true)} className="btn btn-primary">
              <IconPlus size={16} /> Nuevo usuario
            </button>
          </RequirePermission>
        </div>

        {loading ? (
          <div className="p-8 text-center text-slate-400 text-sm">Cargando…</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="table">
              <thead>
                <tr>
                  <th>Usuario</th>
                  <th>Rol</th>
                  <th>Estado</th>
                  <th>Último login</th>
                  <th className="text-right">Acciones</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((u) => (
                  <tr key={u.id}>
                    <td>
                      <div className="flex items-center gap-3">
                        <div className="w-9 h-9 rounded-full bg-gradient-to-br from-blue-500 to-indigo-600 grid place-items-center text-white font-semibold text-sm flex-shrink-0">
                          {(u.full_name || u.email)[0]?.toUpperCase()}
                        </div>
                        <div className="min-w-0">
                          <div className="font-medium text-slate-900">{u.full_name}</div>
                          <div className="text-xs text-slate-500 truncate">{u.email}</div>
                        </div>
                      </div>
                    </td>
                    <td><span className="badge badge-info">{u.role_name}</span></td>
                    <td>
                      {u.is_active
                        ? <span className="badge badge-success"><span className="w-1.5 h-1.5 rounded-full bg-emerald-500" /> Activo</span>
                        : <span className="badge badge-danger"><span className="w-1.5 h-1.5 rounded-full bg-rose-500" /> Inactivo</span>}
                    </td>
                    <td className="text-xs text-slate-500">{u.last_login_at ? new Date(u.last_login_at).toLocaleString("es-CO") : "—"}</td>
                    <td className="text-right whitespace-nowrap">
                      <RequirePermission perm="auth:users:write" fallback={null}>
                        <button onClick={() => setEditing(u)} className="btn btn-ghost btn-sm" title="Editar">
                          <IconEdit size={14} />
                        </button>
                        <button onClick={() => setResetTarget(u)} className="btn btn-ghost btn-sm text-amber-700" title="Reset password">
                          <IconKey size={14} />
                        </button>
                      </RequirePermission>
                    </td>
                  </tr>
                ))}
                {filtered.length === 0 && (
                  <tr><td colSpan={5} className="text-center text-slate-400 py-10">Sin usuarios</td></tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {showCreate && (
        <Modal title="Crear usuario" onClose={() => setShowCreate(false)}>
          <form onSubmit={onCreate} className="space-y-3">
            <Field label="Correo" name="email" type="email" required />
            <Field label="Nombre completo" name="full_name" required />
            <Field label="Contraseña inicial" name="password" type="password" required minLength={8} />
            <RoleSelect roles={roles} name="role_id" />
            {error && <div className="bg-rose-50 border border-rose-200 text-rose-700 text-sm px-3 py-2 rounded-lg">{error}</div>}
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-200">
              <button type="button" onClick={() => setShowCreate(false)} className="btn btn-secondary">Cancelar</button>
              <button className="btn btn-primary">Crear</button>
            </div>
          </form>
        </Modal>
      )}

      {editing && (
        <Modal title={`Editar ${editing.email}`} onClose={() => setEditing(null)}>
          <form onSubmit={onUpdate} className="space-y-3">
            <Field label="Nombre completo" name="full_name" defaultValue={editing.full_name} required />
            <RoleSelect roles={roles} name="role_id" defaultValue={editing.role_id} />
            <label className="inline-flex items-center gap-2 text-sm select-none">
              <input type="checkbox" name="is_active" defaultChecked={editing.is_active} className="w-4 h-4 rounded" />
              <span className="text-slate-700">Usuario activo</span>
            </label>
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-200">
              <button type="button" onClick={() => setEditing(null)} className="btn btn-secondary">Cancelar</button>
              <button className="btn btn-primary">Guardar cambios</button>
            </div>
          </form>
        </Modal>
      )}

      {resetTarget && (
        <Modal title={`Resetear password de ${resetTarget.email}`} onClose={() => setResetTarget(null)}>
          <form onSubmit={onResetPassword} className="space-y-3">
            <Field label="Nueva contraseña" name="new_password" type="password" required minLength={8} />
            <div className="bg-amber-50 border border-amber-200 text-amber-800 text-xs px-3 py-2 rounded-lg">
              ⚠ Esta acción invalida todas las sesiones activas del usuario.
            </div>
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-200">
              <button type="button" onClick={() => setResetTarget(null)} className="btn btn-secondary">Cancelar</button>
              <button className="btn btn-danger">Resetear</button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}

function Field(props: React.InputHTMLAttributes<HTMLInputElement> & { label: string }) {
  const { label, ...rest } = props;
  return (
    <label className="block">
      <span className="label">{label}</span>
      <input {...rest} className="input" />
    </label>
  );
}

function RoleSelect({ roles, name, defaultValue }: { roles: RoleOpt[]; name: string; defaultValue?: number }) {
  return (
    <label className="block">
      <span className="label">Rol</span>
      <select name={name} defaultValue={defaultValue} required className="input">
        <option value="">— Selecciona —</option>
        {roles.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
      </select>
    </label>
  );
}

function MiniMetric({ label, value, icon, color }: { label: string; value: number; icon: React.ReactNode; color: "blue" | "emerald" | "slate" }) {
  const map: Record<string, { bg: string; fg: string }> = {
    blue:    { bg: "bg-blue-50",    fg: "text-blue-600" },
    emerald: { bg: "bg-emerald-50", fg: "text-emerald-600" },
    slate:   { bg: "bg-slate-100",  fg: "text-slate-500" },
  };
  const c = map[color];
  return (
    <div className="card card-pad flex items-center gap-4">
      <span className={`p-2 rounded-lg ${c.bg} ${c.fg}`}>{icon}</span>
      <div>
        <div className="text-xs text-slate-500 uppercase tracking-wider">{label}</div>
        <div className="text-2xl font-bold text-slate-900 tabular-nums">{value}</div>
      </div>
    </div>
  );
}

function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-slate-900/50 backdrop-blur-sm p-4 animate-fade-in">
      <div className="bg-white rounded-2xl shadow-xl w-full max-w-md animate-scale-in">
        <div className="flex justify-between items-center px-6 py-4 border-b border-slate-200">
          <h2 className="text-lg font-semibold text-slate-900">{title}</h2>
          <button onClick={onClose} className="btn btn-ghost btn-sm"><IconX size={16} /></button>
        </div>
        <div className="p-6">{children}</div>
      </div>
    </div>
  );
}
