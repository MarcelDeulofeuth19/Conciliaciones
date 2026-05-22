"use client";

import { useEffect, useState } from "react";
import { authFetch } from "@/lib/auth";
import { RequirePermission } from "@/contexts/AuthContext";
import { IconAudit, IconSearch, IconFilter, IconCheck, IconX, IconAlert } from "@/components/Icons";

const API = process.env.NEXT_PUBLIC_API_URL || "";

interface AuditRow {
  id: number;
  user_id: number | null;
  user_email: string | null;
  action: string;
  event_type: string | null;
  severity: "INFO" | "WARNING" | "CRITICAL" | string;
  resource: string | null;
  resource_id: string | null;
  method: string | null;
  path: string | null;
  status_code: number | null;
  ip: string | null;
  success: boolean;
  error_message: string | null;
  changes: Record<string, { before: any; after: any }> | null;
  payload: any | null;
  created_at: string;
}

// Catálogo de eventos para el filtro UI (mantenerlo sincronizado con backend)
const EVENT_TYPES: { value: string; label: string; group: string }[] = [
  // Auth
  { group: "Auth", value: "auth.login.success", label: "Login exitoso" },
  { group: "Auth", value: "auth.login.failed", label: "Login fallido" },
  { group: "Auth", value: "auth.logout", label: "Logout" },
  { group: "Auth", value: "auth.password.changed", label: "Cambio de password" },
  { group: "Auth", value: "auth.password.reset_by_admin", label: "Password reseteada por admin" },
  { group: "Auth", value: "auth.refresh.reuse_detected", label: "Reuse de refresh token (CRÍTICO)" },
  { group: "Auth", value: "auth.token.refreshed", label: "Refresh token" },
  // Users
  { group: "Usuarios", value: "users.created", label: "Usuario creado" },
  { group: "Usuarios", value: "users.updated", label: "Usuario actualizado" },
  { group: "Usuarios", value: "users.role_changed", label: "Cambio de rol" },
  { group: "Usuarios", value: "users.disabled", label: "Usuario desactivado" },
  { group: "Usuarios", value: "users.enabled", label: "Usuario activado" },
  // Roles
  { group: "Roles", value: "roles.created", label: "Rol creado" },
  { group: "Roles", value: "roles.updated", label: "Rol actualizado" },
  { group: "Roles", value: "roles.permissions_changed", label: "Permisos del rol cambiados" },
  // Payments
  { group: "Pagos", value: "payments.run.queued", label: "Conciliación encolada" },
  { group: "Pagos", value: "payments.run.started", label: "Conciliación iniciada" },
  { group: "Pagos", value: "payments.run.ok", label: "Conciliación OK" },
  { group: "Pagos", value: "payments.run.error", label: "Conciliación con error" },
  { group: "Pagos", value: "payments.cache.hit", label: "Cache hit" },
  { group: "Pagos", value: "payments.excel.downloaded", label: "Excel descargado" },
  { group: "Pagos", value: "payments.notify.sent", label: "Notificación enviada" },
  // HTTP genérico
  { group: "HTTP", value: "http.request", label: "Request HTTP" },
];

export default function AuditPage() {
  return (
    <RequirePermission perm="auth:audit:read">
      <AuditInner />
    </RequirePermission>
  );
}

function AuditInner() {
  const [items, setItems] = useState<AuditRow[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const size = 50;
  const [actionFilter, setActionFilter] = useState("");
  const [userIdFilter, setUserIdFilter] = useState("");
  const [eventType, setEventType] = useState("");
  const [severity, setSeverity] = useState("");
  const [fi, setFi] = useState("");
  const [ff, setFf] = useState("");
  const [loading, setLoading] = useState(false);
  const [selected, setSelected] = useState<AuditRow | null>(null);

  const load = async () => {
    setLoading(true);
    const params = new URLSearchParams({ page: String(page), size: String(size) });
    if (actionFilter) params.set("action", actionFilter);
    if (userIdFilter) params.set("user_id", userIdFilter);
    if (eventType) params.set("event_type", eventType);
    if (severity) params.set("severity", severity);
    if (fi) params.set("fecha_inicio", new Date(fi + "T00:00:00").toISOString());
    if (ff) params.set("fecha_fin", new Date(ff + "T23:59:59").toISOString());
    const res = await authFetch(`${API}/api/v1/auth/audit?${params.toString()}`);
    if (res.ok) {
      const data = await res.json();
      setItems(data.items || []);
      setTotal(data.total || 0);
    }
    setLoading(false);
  };

  useEffect(() => { load(); }, [page]);

  const counts = items.reduce(
    (acc, it) => {
      if (it.severity === "CRITICAL") acc.critical++;
      else if (it.severity === "WARNING") acc.warning++;
      else acc.info++;
      return acc;
    },
    { info: 0, warning: 0, critical: 0 }
  );

  // Group event types by group for select
  const eventGroups = EVENT_TYPES.reduce<Record<string, typeof EVENT_TYPES>>((acc, e) => {
    (acc[e.group] = acc[e.group] || []).push(e);
    return acc;
  }, {});

  return (
    <div className="p-5 lg:p-8 space-y-6">
      <div className="grid grid-cols-1 sm:grid-cols-4 gap-4">
        <Metric label="Eventos en página" value={items.length} icon={<IconAudit size={18} />} color="blue" />
        <Metric label="Info" value={counts.info} icon={<IconCheck size={18} />} color="emerald" />
        <Metric label="Warning" value={counts.warning} icon={<IconAlert size={18} />} color="amber" />
        <Metric label="Critical" value={counts.critical} icon={<IconAlert size={18} />} color="rose" />
      </div>

      <div className="card overflow-hidden">
        <div className="px-5 py-3 border-b border-slate-200 flex flex-wrap items-center gap-2">
          <IconFilter size={15} className="text-slate-400" />

          <select value={eventType} onChange={(e) => setEventType(e.target.value)} className="input py-1.5 text-sm w-auto min-w-[200px]">
            <option value="">Todos los eventos</option>
            {Object.entries(eventGroups).map(([group, evts]) => (
              <optgroup key={group} label={group}>
                {evts.map((e) => <option key={e.value} value={e.value}>{e.label}</option>)}
              </optgroup>
            ))}
          </select>

          <select value={severity} onChange={(e) => setSeverity(e.target.value)} className="input py-1.5 text-sm w-auto">
            <option value="">Severity</option>
            <option value="INFO">INFO</option>
            <option value="WARNING">WARNING</option>
            <option value="CRITICAL">CRITICAL</option>
          </select>

          <input
            placeholder="user_id"
            value={userIdFilter}
            onChange={(e) => setUserIdFilter(e.target.value)}
            className="input py-1.5 text-sm w-24"
          />

          <input type="date" value={fi} onChange={(e) => setFi(e.target.value)} className="input py-1.5 text-sm w-auto" />
          <input type="date" value={ff} onChange={(e) => setFf(e.target.value)} className="input py-1.5 text-sm w-auto" />

          <div className="relative flex-1 min-w-[200px]">
            <IconSearch size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <input
              placeholder="Texto en path/action..."
              value={actionFilter}
              onChange={(e) => setActionFilter(e.target.value)}
              className="input pl-9 py-1.5 text-sm"
            />
          </div>

          <button onClick={() => { setPage(1); load(); }} className="btn btn-primary btn-sm">
            Buscar
          </button>
          <span className="ml-auto text-xs text-slate-500">{total.toLocaleString()} registros</span>
        </div>

        <div className="overflow-x-auto">
          <table className="table">
            <thead>
              <tr>
                <th>Fecha</th>
                <th>Severity</th>
                <th>Evento</th>
                <th>Usuario</th>
                <th>Recurso</th>
                <th>IP</th>
                <th>Resultado</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td colSpan={8} className="text-center text-slate-400 py-8">Cargando…</td></tr>
              ) : items.map((it) => (
                <tr key={it.id} className="cursor-pointer" onClick={() => setSelected(it)}>
                  <td className="text-xs text-slate-500 whitespace-nowrap">{new Date(it.created_at).toLocaleString("es-CO")}</td>
                  <td><SeverityBadge severity={it.severity} /></td>
                  <td className="font-mono text-xs text-slate-700">
                    {it.event_type || <span className="text-slate-400">{it.action}</span>}
                  </td>
                  <td className="text-slate-700">{it.user_email || <span className="text-slate-300">anónimo</span>}</td>
                  <td className="text-xs text-slate-600">
                    {it.resource ? <>{it.resource}{it.resource_id && <span className="text-slate-400"> #{it.resource_id}</span>}</> : "—"}
                  </td>
                  <td className="text-xs text-slate-500 font-mono">{it.ip}</td>
                  <td>
                    {it.success
                      ? <span className="text-emerald-600 inline-flex items-center gap-1 text-xs"><IconCheck size={12} /> OK</span>
                      : <span className="text-rose-600 inline-flex items-center gap-1 text-xs" title={it.error_message || ""}><IconX size={12} /> Error</span>}
                  </td>
                  <td>
                    {(it.changes || it.payload) && <span className="text-blue-600 text-xs">ver →</span>}
                  </td>
                </tr>
              ))}
              {!loading && items.length === 0 && (
                <tr><td colSpan={8} className="text-center text-slate-400 py-10">Sin registros</td></tr>
              )}
            </tbody>
          </table>
        </div>

        <div className="px-5 py-3 border-t border-slate-200 flex items-center justify-between">
          <span className="text-xs text-slate-500">Página {page} de {Math.max(1, Math.ceil(total / size))}</span>
          <div className="flex gap-1">
            <button disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))} className="btn btn-secondary btn-sm">← Anterior</button>
            <button disabled={page * size >= total} onClick={() => setPage((p) => p + 1)} className="btn btn-secondary btn-sm">Siguiente →</button>
          </div>
        </div>
      </div>

      {selected && <AuditDetail row={selected} onClose={() => setSelected(null)} />}
    </div>
  );
}

function SeverityBadge({ severity }: { severity: string }) {
  if (severity === "CRITICAL") return <span className="badge badge-danger">CRITICAL</span>;
  if (severity === "WARNING") return <span className="badge badge-warn">WARNING</span>;
  return <span className="badge badge-info">INFO</span>;
}

function AuditDetail({ row, onClose }: { row: AuditRow; onClose: () => void }) {
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-slate-900/50 backdrop-blur-sm p-4 animate-fade-in" onClick={onClose}>
      <div className="bg-white rounded-2xl shadow-xl w-full max-w-2xl max-h-[90vh] overflow-hidden flex flex-col animate-scale-in" onClick={(e) => e.stopPropagation()}>
        <div className="flex justify-between items-center px-6 py-4 border-b border-slate-200">
          <div>
            <h2 className="text-lg font-semibold text-slate-900">Detalle de evento</h2>
            <p className="text-xs text-slate-500 mt-0.5">{new Date(row.created_at).toLocaleString("es-CO")}</p>
          </div>
          <button onClick={onClose} className="btn btn-ghost btn-sm"><IconX size={16} /></button>
        </div>
        <div className="flex-1 overflow-y-auto p-6 space-y-4">
          <div className="grid grid-cols-2 gap-4 text-sm">
            <KV label="Evento" value={row.event_type || row.action} mono />
            <KV label="Severity" value={<SeverityBadge severity={row.severity} />} />
            <KV label="Usuario" value={row.user_email || "anónimo"} />
            <KV label="Recurso" value={row.resource ? `${row.resource}${row.resource_id ? " #" + row.resource_id : ""}` : "—"} />
            <KV label="IP" value={row.ip || "—"} mono />
            <KV label="Path" value={row.path || "—"} mono />
            <KV label="Status code" value={row.status_code ?? "—"} />
            <KV label="Resultado" value={row.success ? "OK" : "Error"} />
          </div>

          {row.changes && Object.keys(row.changes).length > 0 && (
            <div>
              <div className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">Cambios</div>
              <div className="space-y-2">
                {Object.entries(row.changes).map(([field, diff]) => (
                  <div key={field} className="bg-slate-50 border border-slate-200 rounded-lg p-3">
                    <div className="font-mono text-xs text-slate-700 mb-1">{field}</div>
                    <div className="grid grid-cols-2 gap-2 text-xs">
                      <div className="bg-rose-50 border border-rose-200 rounded px-2 py-1">
                        <div className="text-[10px] text-rose-600 uppercase">antes</div>
                        <div className="font-mono text-rose-800 break-all">{stringify(diff.before)}</div>
                      </div>
                      <div className="bg-emerald-50 border border-emerald-200 rounded px-2 py-1">
                        <div className="text-[10px] text-emerald-600 uppercase">después</div>
                        <div className="font-mono text-emerald-800 break-all">{stringify(diff.after)}</div>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {row.payload && (
            <div>
              <div className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">Payload</div>
              <pre className="bg-slate-900 text-slate-100 p-3 rounded-lg text-xs overflow-x-auto">{JSON.stringify(row.payload, null, 2)}</pre>
            </div>
          )}

          {row.error_message && (
            <div>
              <div className="text-xs font-semibold uppercase tracking-wider text-rose-600 mb-2">Error</div>
              <pre className="bg-rose-50 border border-rose-200 text-rose-800 p-3 rounded-lg text-xs overflow-x-auto">{row.error_message}</pre>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function KV({ label, value, mono = false }: { label: string; value: React.ReactNode; mono?: boolean }) {
  return (
    <div>
      <div className="text-[10.5px] font-semibold uppercase tracking-wider text-slate-500">{label}</div>
      <div className={`text-slate-900 ${mono ? "font-mono text-xs" : "text-sm"} mt-0.5 break-words`}>{value}</div>
    </div>
  );
}

function stringify(v: any): string {
  if (v === null || v === undefined) return "—";
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}

function Metric({ label, value, icon, color }: { label: string; value: number; icon: React.ReactNode; color: "blue" | "emerald" | "amber" | "rose" }) {
  const map: Record<string, { bg: string; fg: string }> = {
    blue:    { bg: "bg-blue-50",    fg: "text-blue-600" },
    emerald: { bg: "bg-emerald-50", fg: "text-emerald-600" },
    amber:   { bg: "bg-amber-50",   fg: "text-amber-600" },
    rose:    { bg: "bg-rose-50",    fg: "text-rose-600" },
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
