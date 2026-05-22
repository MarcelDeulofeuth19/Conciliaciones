"use client";

import { useEffect, useState, FormEvent } from "react";
import { authFetch } from "@/lib/auth";
import { RequirePermission, useAuth } from "@/contexts/AuthContext";
import { IconShield, IconPlus, IconX, IconEdit, IconEye } from "@/components/Icons";

const API = process.env.NEXT_PUBLIC_API_URL || "";

interface Permission { id: number; name: string; description: string | null; module: string; }
interface Role { id: number; name: string; description: string | null; is_system: boolean; permissions: Permission[]; }

export default function RolesPage() {
  return (
    <RequirePermission perm="auth:roles:read">
      <RolesInner />
    </RequirePermission>
  );
}

function RolesInner() {
  const { hasPermission } = useAuth();
  const canEdit = hasPermission("auth:roles:write");
  const [roles, setRoles] = useState<Role[]>([]);
  const [permissions, setPermissions] = useState<Permission[]>([]);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState<Role | null>(null);
  const [showCreate, setShowCreate] = useState(false);

  const reload = async () => {
    setLoading(true);
    try {
      const [rRes, pRes] = await Promise.all([
        authFetch(`${API}/api/v1/auth/roles`),
        authFetch(`${API}/api/v1/auth/permissions`),
      ]);
      if (rRes.ok) setRoles(await rRes.json());
      if (pRes.ok) setPermissions(await pRes.json());
    } finally { setLoading(false); }
  };
  useEffect(() => { reload(); }, []);

  const permsByModule = permissions.reduce<Record<string, Permission[]>>((acc, p) => {
    (acc[p.module] = acc[p.module] || []).push(p); return acc;
  }, {});

  const onUpdate = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!editing) return;
    const fd = new FormData(e.currentTarget);
    const description = fd.get("description") as string;
    const permission_ids = permissions.filter((p) => fd.get(`perm_${p.id}`) === "on").map((p) => p.id);
    const body: any = { description };
    if (!editing.is_system) body.permission_ids = permission_ids;
    const res = await authFetch(`${API}/api/v1/auth/roles/${editing.id}`, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    if (res.ok) { setEditing(null); reload(); }
  };

  const onCreate = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    const body = {
      name: fd.get("name") as string,
      description: fd.get("description") as string,
      permission_ids: permissions.filter((p) => fd.get(`perm_${p.id}`) === "on").map((p) => p.id),
    };
    const res = await authFetch(`${API}/api/v1/auth/roles`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    if (res.ok) { setShowCreate(false); reload(); }
  };

  return (
    <div className="p-5 lg:p-8 space-y-6">
      <div className="flex justify-between items-center">
        <p className="text-sm text-slate-500">{roles.length} roles · {permissions.length} permisos definidos</p>
        {canEdit && (
          <button onClick={() => setShowCreate(true)} className="btn btn-primary">
            <IconPlus size={16} /> Nuevo rol
          </button>
        )}
      </div>

      {loading ? <p className="text-slate-400 text-sm">Cargando…</p> : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {roles.map((r) => <RoleCard key={r.id} role={r} canEdit={canEdit} onEdit={() => setEditing(r)} />)}
        </div>
      )}

      {editing && (
        <Modal title={`${editing.is_system ? "Rol del sistema:" : "Editar rol"} ${editing.name}`} wide onClose={() => setEditing(null)}>
          <form onSubmit={onUpdate}>
            <PermsForm role={editing} permsByModule={permsByModule} readOnly={editing.is_system} />
            <div className="flex justify-end gap-2 pt-4 mt-4 border-t border-slate-200">
              <button type="button" onClick={() => setEditing(null)} className="btn btn-secondary">Cerrar</button>
              {!editing.is_system && <button className="btn btn-primary">Guardar cambios</button>}
            </div>
          </form>
        </Modal>
      )}

      {showCreate && (
        <Modal title="Nuevo rol" wide onClose={() => setShowCreate(false)}>
          <form onSubmit={onCreate}>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 mb-4">
              <label className="block">
                <span className="label">Nombre</span>
                <input name="name" required className="input" placeholder="Ej: Operaciones" />
              </label>
              <label className="block">
                <span className="label">Descripción</span>
                <input name="description" className="input" placeholder="Resumen de qué hace este rol" />
              </label>
            </div>
            <PermsForm role={null} permsByModule={permsByModule} readOnly={false} />
            <div className="flex justify-end gap-2 pt-4 mt-4 border-t border-slate-200">
              <button type="button" onClick={() => setShowCreate(false)} className="btn btn-secondary">Cancelar</button>
              <button className="btn btn-primary">Crear rol</button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}

function RoleCard({ role, canEdit, onEdit }: { role: Role; canEdit: boolean; onEdit: () => void }) {
  const byModule = role.permissions.reduce<Record<string, number>>((acc, p) => {
    acc[p.module] = (acc[p.module] || 0) + 1; return acc;
  }, {});
  return (
    <div className="card card-pad flex flex-col gap-4 animate-fade-in">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0 flex-1">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-indigo-500 to-blue-600 grid place-items-center text-white flex-shrink-0">
            <IconShield size={18} />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h3 className="font-semibold text-slate-900">{role.name}</h3>
              {role.is_system && <span className="badge badge-neutral">Sistema</span>}
            </div>
            <p className="text-xs text-slate-500 mt-0.5">{role.description}</p>
          </div>
        </div>
        {canEdit && (
          <button onClick={onEdit} className="btn btn-ghost btn-sm flex-shrink-0">
            {role.is_system ? <><IconEye size={14} /> Ver</> : <><IconEdit size={14} /> Editar</>}
          </button>
        )}
      </div>

      <div className="border-t border-slate-100 pt-3">
        <div className="text-[10.5px] font-semibold uppercase tracking-wider text-slate-500 mb-2">
          {role.permissions.length} permiso{role.permissions.length !== 1 ? "s" : ""}
        </div>
        <div className="flex flex-wrap gap-1.5">
          {Object.entries(byModule).map(([mod, count]) => (
            <span key={mod} className="badge badge-info">
              {mod} · {count}
            </span>
          ))}
          {role.permissions.length === 0 && <span className="text-xs text-slate-400 italic">Sin permisos asignados</span>}
        </div>
      </div>
    </div>
  );
}

function PermsForm({ role, permsByModule, readOnly }: { role: Role | null; permsByModule: Record<string, Permission[]>; readOnly: boolean }) {
  const selected = new Set<number>(role?.permissions.map((p) => p.id) || []);
  return (
    <>
      {role && (
        <label className="block mb-3">
          <span className="label">Descripción</span>
          <input name="description" defaultValue={role.description || ""} disabled={readOnly} className="input disabled:bg-slate-50" />
        </label>
      )}
      <div className="space-y-3 max-h-[55vh] overflow-y-auto pr-2">
        {Object.entries(permsByModule).map(([module, perms]) => (
          <fieldset key={module} className="border border-slate-200 rounded-lg p-4">
            <legend className="px-2 text-xs font-semibold uppercase tracking-wider text-slate-600">{module}</legend>
            <div className="space-y-2 mt-1">
              {perms.map((p) => (
                <label key={p.id} className="flex items-start gap-2.5 text-sm hover:bg-slate-50 rounded p-1.5 -mx-1.5 cursor-pointer">
                  <input type="checkbox" name={`perm_${p.id}`} defaultChecked={selected.has(p.id)} disabled={readOnly}
                    className="mt-0.5 w-4 h-4 rounded" />
                  <div className="flex-1 min-w-0">
                    <div className="font-mono text-xs text-slate-800">{p.name}</div>
                    <div className="text-xs text-slate-500">{p.description}</div>
                  </div>
                </label>
              ))}
            </div>
          </fieldset>
        ))}
      </div>
    </>
  );
}

function Modal({ title, onClose, children, wide = false }: { title: string; onClose: () => void; children: React.ReactNode; wide?: boolean }) {
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-slate-900/50 backdrop-blur-sm p-4 animate-fade-in">
      <div className={`bg-white rounded-2xl shadow-xl w-full ${wide ? "max-w-3xl" : "max-w-md"} max-h-[92vh] flex flex-col animate-scale-in`}>
        <div className="flex justify-between items-center px-6 py-4 border-b border-slate-200">
          <h2 className="text-lg font-semibold text-slate-900">{title}</h2>
          <button onClick={onClose} className="btn btn-ghost btn-sm"><IconX size={16} /></button>
        </div>
        <div className="flex-1 overflow-y-auto p-6">{children}</div>
      </div>
    </div>
  );
}
