"use client";

import { useEffect, useState } from "react";
import { authFetch } from "@/lib/auth";
import { RequirePermission, useAuth } from "@/contexts/AuthContext";
import {
  IconTrendUp, IconCheckCircle, IconAlert, IconSearch, IconRefresh,
  IconX, IconEye,
} from "@/components/Icons";

const API = process.env.NEXT_PUBLIC_API_URL || "";

export default function DashboardPage() {
  return (
    <RequirePermission perm="conciliation:history:read">
      <DashboardInner />
    </RequirePermission>
  );
}

function DashboardInner() {
  const { hasPermission } = useAuth();
  const canExecute = hasPermission("conciliation:execute");

  const [loading, setLoading] = useState(false);
  const [history, setHistory] = useState<any[]>([]);
  const [page, setPage] = useState(1);
  const [totalItems, setTotalItems] = useState(0);
  const [globalStats, setGlobalStats] = useState({ total_ejecuciones: 0, total_exitosos: 0, total_diferencias: 0 });
  const [isDetailModalOpen, setDetailModalOpen] = useState(false);
  const [selectedDetails, setSelectedDetails] = useState<any[]>([]);
  const [selectedDetailSummary, setSelectedDetailSummary] = useState<any>(null);
  const [isManualOpen, setManualOpen] = useState(false);
  const [rules, setRules] = useState<any[]>([]);

  const [filterCruce, setFilterCruce] = useState("");
  const [filterEstado, setFilterEstado] = useState("");
  const [filterFi, setFilterFi] = useState("");
  const [filterFf, setFilterFf] = useState("");
  const [search, setSearch] = useState("");

  const fetchHistory = async (pageToFetch = 1) => {
    let url = `${API}/api/v1/conciliation/history?page=${pageToFetch}&size=10`;
    if (filterCruce) url += `&cruce=${encodeURIComponent(filterCruce)}`;
    if (filterEstado && filterEstado !== "Todos") url += `&estado=${encodeURIComponent(filterEstado)}`;
    if (filterFi) url += `&fecha_inicio=${encodeURIComponent(new Date(filterFi + "T00:00:00").toISOString())}`;
    if (filterFf) url += `&fecha_fin=${encodeURIComponent(new Date(filterFf + "T23:59:59").toISOString())}`;
    const res = await authFetch(url);
    if (res.ok) {
      const data = await res.json();
      setHistory(data.items || []);
      setTotalItems(data.total || 0);
      setPage(data.page || 1);
      if (data.global_stats) setGlobalStats(data.global_stats);
    }
  };

  const fetchRules = async () => {
    const res = await authFetch(`${API}/api/v1/conciliation/rules`);
    if (res.ok) setRules(await res.json());
  };

  useEffect(() => { fetchHistory(1); }, [filterCruce, filterEstado, filterFi, filterFf]);
  useEffect(() => { fetchRules(); }, []);

  const clearFilters = () => { setFilterCruce(""); setFilterEstado(""); setFilterFi(""); setFilterFf(""); };

  const submitManualExecute = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setManualOpen(false);
    setLoading(true);
    const fd = new FormData(e.currentTarget);
    const ruleId = fd.get("rule_id");
    const startDate = fd.get("start_date") as string;
    const endDate = fd.get("end_date") as string;
    if (!ruleId) { alert("Debes seleccionar una regla."); setLoading(false); return; }
    let url = `${API}/api/v1/conciliation/execute/${ruleId}`;
    const params = new URLSearchParams();
    if (startDate) params.append("start_date", new Date(startDate).toISOString());
    if (endDate) params.append("end_date", new Date(endDate).toISOString());
    if (params.toString()) url += `?${params.toString()}`;
    try {
      const res = await authFetch(url, { method: "POST" });
      if (res.ok) {
        const data = await res.json();
        fetchHistory(1);
        alert(`Ejecución finalizada.\nExitosos: ${data.summary?.total_exitosos ?? 0}\nDiferencias: ${data.summary?.total_diferencias ?? 0}`);
      } else {
        const j = await res.json().catch(() => ({}));
        alert(`Error: ${j.detail || "Falló la ejecución"}`);
      }
    } finally { setLoading(false); }
  };

  const verDetalle = async (id: number) => {
    const res = await authFetch(`${API}/api/v1/conciliation/history/${id}`);
    if (res.ok) {
      const data = await res.json();
      setSelectedDetails(data.detalles || []);
      setSelectedDetailSummary(data);
      setDetailModalOpen(true);
    }
  };

  const filteredHistory = search
    ? history.filter((h) => (h.nombre_cruce || "").toLowerCase().includes(search.toLowerCase()))
    : history;

  return (
    <div className="p-5 lg:p-8 space-y-6">
      {/* Action bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="relative max-w-sm flex-1 min-w-[200px]">
          <IconSearch size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            placeholder="Buscar por nombre de cruce..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="input pl-9"
          />
        </div>
        <div className="flex gap-2">
          <button onClick={() => fetchHistory(1)} className="btn btn-ghost btn-sm" title="Refrescar">
            <IconRefresh size={14} /> Refrescar
          </button>
          {canExecute && (
            <button onClick={() => setManualOpen(true)} disabled={loading} className="btn btn-primary">
              {loading ? <><span className="spinner" /> Ejecutando…</> : <><IconTrendUp size={16} /> Ejecutar cruce</>}
            </button>
          )}
        </div>
      </div>

      {/* KPI cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <StatCard
          label="Cruces históricos"
          value={globalStats.total_ejecuciones.toLocaleString()}
          sub={`${rules.length} reglas configuradas`}
          color="blue"
          icon={<IconTrendUp size={18} />}
        />
        <StatCard
          label="Transacciones exitosas"
          value={globalStats.total_exitosos.toLocaleString()}
          sub="acumuladas en el periodo"
          color="emerald"
          icon={<IconCheckCircle size={18} />}
        />
        <StatCard
          label="Diferencias detectadas"
          value={globalStats.total_diferencias.toLocaleString()}
          sub="requieren revisión"
          color={globalStats.total_diferencias > 0 ? "rose" : "slate"}
          icon={<IconAlert size={18} />}
        />
      </div>

      {/* Filtros */}
      <div className="card card-pad">
        <div className="flex items-center justify-between mb-4">
          <h3 className="font-semibold text-slate-800 text-sm">Filtros</h3>
          <button onClick={clearFilters} className="text-xs text-slate-500 hover:text-slate-700">Limpiar</button>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          <div>
            <label className="label">Cruce (regla)</label>
            <select value={filterCruce} onChange={(e) => setFilterCruce(e.target.value)} className="input">
              <option value="">Todos los cruces</option>
              {rules.map((r) => <option key={r.id} value={r.nombre}>{r.nombre}</option>)}
            </select>
          </div>
          <div>
            <label className="label">Estado</label>
            <select value={filterEstado} onChange={(e) => setFilterEstado(e.target.value)} className="input">
              <option value="">Todos</option>
              <option value="Exitoso">Exitoso</option>
              <option value="Con Diferencias">Con Diferencias</option>
            </select>
          </div>
          <div>
            <label className="label">Desde</label>
            <input type="date" value={filterFi} onChange={(e) => setFilterFi(e.target.value)} className="input" />
          </div>
          <div>
            <label className="label">Hasta</label>
            <input type="date" value={filterFf} onChange={(e) => setFilterFf(e.target.value)} className="input" />
          </div>
        </div>
      </div>

      {/* Historial */}
      <div className="card overflow-hidden">
        <div className="px-5 py-3 border-b border-slate-200">
          <h2 className="font-semibold text-slate-800">Últimas ejecuciones</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="table">
            <thead>
              <tr>
                <th>Cruce</th>
                <th>Fecha ejecución</th>
                <th className="text-right">Exitosas</th>
                <th className="text-right">Diferencias</th>
                <th>Estado</th>
                <th className="text-right">Acciones</th>
              </tr>
            </thead>
            <tbody>
              {filteredHistory.length === 0 ? (
                <tr><td colSpan={6} className="text-center text-slate-400 py-10">Sin ejecuciones registradas</td></tr>
              ) : filteredHistory.map((row) => (
                <tr key={row.id}>
                  <td className="font-medium text-slate-900">{row.nombre_cruce}</td>
                  <td className="text-slate-600 text-xs">{new Date(row.fecha_ejecucion).toLocaleString("es-CO")}</td>
                  <td className="text-right tabular-nums">
                    <span className="badge badge-info">{row.total_exitosos.toLocaleString()}</span>
                  </td>
                  <td className="text-right tabular-nums">
                    {row.total_diferencias === 0
                      ? <span className="text-slate-400">0</span>
                      : <span className="text-rose-600 font-medium">{row.total_diferencias.toLocaleString()}</span>}
                  </td>
                  <td>
                    {row.total_diferencias === 0
                      ? <span className="badge badge-success"><span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />Completado</span>
                      : <span className="badge badge-warn"><span className="w-1.5 h-1.5 rounded-full bg-amber-500" />Con diferencias</span>}
                  </td>
                  <td className="text-right">
                    <button onClick={() => verDetalle(row.id)} className="btn btn-ghost btn-sm">
                      <IconEye size={14} /> Ver
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {totalItems > 0 && (
          <div className="px-5 py-3 border-t border-slate-200 flex items-center justify-between">
            <span className="text-xs text-slate-500">
              Mostrando <b className="text-slate-700">{(page - 1) * 10 + 1}</b>–<b className="text-slate-700">{Math.min(page * 10, totalItems)}</b> de <b className="text-slate-700">{totalItems}</b>
            </span>
            <div className="flex gap-1">
              <button disabled={page === 1} onClick={() => fetchHistory(page - 1)} className="btn btn-secondary btn-sm">← Anterior</button>
              <button disabled={page * 10 >= totalItems} onClick={() => fetchHistory(page + 1)} className="btn btn-secondary btn-sm">Siguiente →</button>
            </div>
          </div>
        )}
      </div>

      {/* Modal detalle */}
      {isDetailModalOpen && (
        <Modal title={`Detalle de ${selectedDetailSummary?.nombre_cruce || ""}`} wide onClose={() => setDetailModalOpen(false)}>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-5">
            <MiniStat label="Leídos en A" value={selectedDetailSummary?.total_registros_a} />
            <MiniStat label="Leídos en B" value={selectedDetailSummary?.total_registros_b} />
            <MiniStat label="Faltantes en A" value={selectedDetailSummary?.total_faltantes_a} color="rose" />
            <MiniStat label="Faltantes en B" value={selectedDetailSummary?.total_faltantes_b} color="rose" />
          </div>

          {selectedDetails.length === 0 ? (
            <div className="text-center py-10 text-slate-400 text-sm">Sin detalles fila a fila</div>
          ) : (
            <div className="card overflow-hidden">
              <div className="overflow-x-auto max-h-[55vh]">
                <table className="table">
                  <thead className="sticky top-0 bg-slate-50 z-10">
                    <tr>
                      <th>#</th><th>Origen A</th><th>Origen B</th><th>Estado</th><th>Detalle</th>
                    </tr>
                  </thead>
                  <tbody>
                    {selectedDetails.map((det, idx) => (
                      <tr key={idx}>
                        <td className="text-slate-400 font-mono text-xs">{idx + 1}</td>
                        <td className="font-mono text-xs">{det.id_origen_a || <span className="text-slate-300 italic">sin par</span>}</td>
                        <td className="font-mono text-xs">{det.id_origen_b || <span className="text-slate-300 italic">sin par</span>}</td>
                        <td><EstadoBadge estado={det.estado} /></td>
                        <td className="text-xs text-slate-500">
                          {det.diferencia !== null && <span className="block font-semibold text-slate-700 mb-0.5">Δ {det.diferencia}</span>}
                          {det.detalle}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </Modal>
      )}

      {/* Modal cruce manual */}
      {isManualOpen && (
        <Modal title="Ejecutar cruce manual" onClose={() => setManualOpen(false)}>
          <form onSubmit={submitManualExecute} className="space-y-4">
            <div>
              <label className="label">Regla</label>
              <select name="rule_id" required className="input">
                <option value="">— Seleccionar regla —</option>
                {rules.map((r) => <option key={r.id} value={r.id}>{r.nombre}</option>)}
              </select>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="label">Desde</label>
                <input type="datetime-local" name="start_date" className="input" />
              </div>
              <div>
                <label className="label">Hasta</label>
                <input type="datetime-local" name="end_date" className="input" />
              </div>
            </div>
            <p className="text-xs text-slate-400">Si no especificas fechas, se usan los días configurados en la regla.</p>
            <div className="flex justify-end gap-2 pt-2 border-t border-slate-200">
              <button type="button" onClick={() => setManualOpen(false)} className="btn btn-secondary">Cancelar</button>
              <button type="submit" className="btn btn-primary">Ejecutar</button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}

/* ============================================================
   Sub-components
============================================================ */

function StatCard({ label, value, sub, color, icon }: {
  label: string; value: string; sub?: string;
  color: "blue" | "emerald" | "rose" | "slate";
  icon: React.ReactNode;
}) {
  const map: Record<string, { bg: string; fg: string }> = {
    blue:    { bg: "bg-blue-50",    fg: "text-blue-600" },
    emerald: { bg: "bg-emerald-50", fg: "text-emerald-600" },
    rose:    { bg: "bg-rose-50",    fg: "text-rose-600" },
    slate:   { bg: "bg-slate-100",  fg: "text-slate-500" },
  };
  const c = map[color];
  return (
    <div className="card card-pad">
      <div className="flex items-start justify-between mb-2">
        <span className="text-xs font-medium text-slate-500 uppercase tracking-wider">{label}</span>
        <span className={`p-1.5 rounded-lg ${c.bg} ${c.fg}`}>{icon}</span>
      </div>
      <div className="text-3xl font-bold text-slate-900 tabular-nums">{value}</div>
      {sub && <div className="text-xs text-slate-500 mt-1">{sub}</div>}
    </div>
  );
}

function MiniStat({ label, value, color }: { label: string; value: any; color?: "rose" }) {
  return (
    <div className={`rounded-lg border ${color === "rose" ? "bg-rose-50 border-rose-200" : "bg-slate-50 border-slate-200"} p-3 text-center`}>
      <p className={`text-xs ${color === "rose" ? "text-rose-700" : "text-slate-500"} font-medium`}>{label}</p>
      <p className={`text-2xl font-bold ${color === "rose" ? "text-rose-700" : "text-slate-900"} tabular-nums mt-0.5`}>{value ?? "—"}</p>
    </div>
  );
}

function EstadoBadge({ estado }: { estado: string }) {
  if (estado === "EXITOSO") return <span className="badge badge-success">EXITOSO</span>;
  if (estado === "FALLIDO_MONTO") return <span className="badge badge-warn">FALLO MONTO</span>;
  if (estado?.startsWith("FALTANTE")) return <span className="badge badge-danger">{estado.replace("_", " ")}</span>;
  if (estado?.startsWith("LLAVE_FALTANTE")) return <span className="badge badge-warn">SIN LLAVE</span>;
  return <span className="badge badge-neutral">{estado}</span>;
}

function Modal({ title, children, onClose, wide = false }: { title: string; children: React.ReactNode; onClose: () => void; wide?: boolean; }) {
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-slate-900/50 backdrop-blur-sm p-4 animate-fade-in">
      <div className={`bg-white rounded-2xl shadow-xl w-full ${wide ? "max-w-6xl" : "max-w-md"} max-h-[92vh] overflow-hidden flex flex-col animate-scale-in`}>
        <div className="flex justify-between items-center px-6 py-4 border-b border-slate-200">
          <h2 className="text-lg font-semibold text-slate-900">{title}</h2>
          <button onClick={onClose} className="btn btn-ghost btn-sm"><IconX size={16} /></button>
        </div>
        <div className="flex-1 overflow-y-auto p-6">{children}</div>
      </div>
    </div>
  );
}
