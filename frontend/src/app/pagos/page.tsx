"use client";

import { useEffect, useState, FormEvent } from "react";
import { authFetch } from "@/lib/auth";
import { RequirePermission, useAuth } from "@/contexts/AuthContext";
import {
  IconPlus, IconDownload, IconEye, IconRefresh, IconCheck, IconAlert,
  IconClock, IconFilter, IconUpload, IconX,
} from "@/components/Icons";

const API = process.env.NEXT_PUBLIC_API_URL || "";

interface Run {
  id: number;
  user_email: string | null;
  fecha_inicio: string;
  fecha_fin: string;
  status: string;
  error_message: string | null;
  started_at: string;
  finished_at: string | null;
  duracion_seg: number;
  total_corresponsales: number;
  total_conciliados: number;
  total_multiples: number;
  total_no_concilia: number;
  valor_total: number;
  valor_conciliado: number;
  diferencia_internas_vs_corresp: number;
  excel_disponible: boolean;
  notified_email: boolean;
  input_hash?: string | null;
  served_from_cache_of?: number | null;
}

interface RunDetail {
  id: number;
  status: string;
  error_message: string | null;
  fecha_inicio: string;
  fecha_fin: string;
  started_at: string;
  finished_at: string | null;
  excel_disponible: boolean;
  served_from_cache_of?: number | null;
  kpis: any | null;
}

interface Item {
  id: number;
  origen: string;
  estado: string;
  cus: string | null;
  cedula: string | null;
  valor: number;
  fecha: string;
  contrato_recup: string | null;
  metodo_match: string | null;
  fuente_recaudo: string | null;
  diagnostico: string | null;
  accion: string | null;
}

export default function PagosPage() {
  return (
    <RequirePermission perm="payments:view">
      <PagosInner />
    </RequirePermission>
  );
}

function PagosInner() {
  const { hasPermission } = useAuth();
  const canExecute = hasPermission("payments:execute");
  const canDownload = hasPermission("payments:download");

  const [runs, setRuns] = useState<Run[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedRun, setSelectedRun] = useState<RunDetail | null>(null);
  const [items, setItems] = useState<Item[]>([]);
  const [itemEstado, setItemEstado] = useState<string>("");
  const [itemOrigen, setItemOrigen] = useState<string>("");
  const [showRun, setShowRun] = useState(false);
  const [pollingId, setPollingId] = useState<number | null>(null);

  const loadRuns = async () => {
    setLoading(true);
    const res = await authFetch(`${API}/api/v1/payments/runs?page=1&size=20`);
    if (res.ok) {
      const data = await res.json();
      setRuns(data.items || []);
    }
    setLoading(false);
  };

  useEffect(() => { loadRuns(); }, []);

  useEffect(() => {
    if (!pollingId) return;
    const t = setInterval(async () => {
      const res = await authFetch(`${API}/api/v1/payments/runs/${pollingId}`);
      if (res.ok) {
        const r: RunDetail = await res.json();
        if (r.status === "OK" || r.status === "ERROR") {
          setPollingId(null);
          loadRuns();
        }
      }
    }, 3000);
    return () => clearInterval(t);
  }, [pollingId]);

  const [cacheNotice, setCacheNotice] = useState<{ runId: number; cachedId: number; ageDays: number | null } | null>(null);
  const [submittingRun, setSubmittingRun] = useState(false);

  const onSubmitRun = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    // Guard contra doble/triple submit: si ya hay un POST en vuelo, ignorar.
    if (submittingRun) return;
    const form = e.currentTarget;
    const fd = new FormData(form);
    const fi = (fd.get("fecha_inicio") as string) + "T00:00:00";
    const ff = (fd.get("fecha_fin") as string) + "T23:59:59";
    fd.set("fecha_inicio", fi);
    fd.set("fecha_fin", ff);
    setSubmittingRun(true);
    try {
      const res = await authFetch(`${API}/api/v1/payments/run`, { method: "POST", body: fd });
      if (res.ok) {
        const data = await res.json();
        setShowRun(false);
        form.reset();
        loadRuns();
        if (data.from_cache) {
          setCacheNotice({ runId: data.run_id, cachedId: data.cached_run_id, ageDays: data.cached_run_age_days });
        } else if (data.status === "QUEUED") {
          setPollingId(data.run_id);
        }
      } else {
        const j = await res.json().catch(() => ({}));
        alert(`Error: ${j.detail || res.statusText}`);
      }
    } finally {
      setSubmittingRun(false);
    }
  };

  const openDetail = async (id: number) => {
    const [rRes, iRes] = await Promise.all([
      authFetch(`${API}/api/v1/payments/runs/${id}`),
      authFetch(`${API}/api/v1/payments/runs/${id}/items?page=1&size=200${itemEstado ? `&estado=${itemEstado}` : ""}${itemOrigen ? `&origen=${itemOrigen}` : ""}`),
    ]);
    if (rRes.ok) setSelectedRun(await rRes.json());
    if (iRes.ok) { const d = await iRes.json(); setItems(d.items || []); }
  };

  useEffect(() => {
    if (selectedRun) openDetail(selectedRun.id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [itemEstado, itemOrigen]);

  const downloadExcel = (id: number) => {
    authFetch(`${API}/api/v1/payments/runs/${id}/excel`).then(async (r) => {
      if (!r.ok) { alert("Error descargando Excel"); return; }
      const blob = await r.blob();
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `conciliacion_pagos_run${id}.xlsx`;
      a.click();
      URL.revokeObjectURL(a.href);
    });
  };

  const ultimoRun = runs.find((r) => r.status === "OK");

  return (
    <div className="p-5 lg:p-8 space-y-6">
      {/* Action bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-sm text-slate-500">
            {runs.length > 0 ? `${runs.length} ejecucion${runs.length !== 1 ? "es" : ""} registrada${runs.length !== 1 ? "s" : ""}` : "Sin ejecuciones aún"}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button onClick={loadRuns} className="btn btn-ghost btn-sm" title="Refrescar">
            <IconRefresh size={15} /> Refrescar
          </button>
          {canExecute && (
            <button onClick={() => setShowRun(true)} className="btn btn-primary">
              <IconPlus size={16} /> Nueva ejecución
            </button>
          )}
        </div>
      </div>

      {cacheNotice && (
        <div className="card card-pad border-emerald-200 bg-emerald-50 flex items-start gap-3 animate-fade-in">
          <IconCheck size={20} className="text-emerald-600 flex-shrink-0 mt-0.5" />
          <div className="flex-1">
            <div className="font-semibold text-emerald-900">Resultado servido desde cache</div>
            <div className="text-sm text-emerald-800 mt-0.5">
              Ya habíamos conciliado este periodo con estos mismos archivos en el run <b>#{cacheNotice.cachedId}</b>
              {cacheNotice.ageDays !== null && ` (hace ${cacheNotice.ageDays} día${cacheNotice.ageDays !== 1 ? "s" : ""})`}.
              Se creó el run virtual <b>#{cacheNotice.runId}</b> apuntando a esos datos.
            </div>
            <div className="mt-2 flex gap-2">
              <button onClick={() => openDetail(cacheNotice.runId)} className="btn btn-secondary btn-sm">Ver detalle</button>
              <button onClick={() => downloadExcel(cacheNotice.runId)} className="btn btn-secondary btn-sm">
                <IconDownload size={14} /> Descargar Excel
              </button>
              <button onClick={() => setCacheNotice(null)} className="btn btn-ghost btn-sm ml-auto">Cerrar</button>
            </div>
          </div>
        </div>
      )}

      {/* KPIs último run */}
      {ultimoRun && <UltimoRunKPIs run={ultimoRun} />}

      {/* Historial */}
      <div className="card overflow-hidden">
        <div className="px-5 py-3 border-b border-slate-200 flex items-center justify-between">
          <h2 className="font-semibold text-slate-800">Historial de ejecuciones</h2>
          {pollingId && (
            <span className="badge badge-info flex items-center gap-1.5">
              <span className="spinner" /> Procesando run #{pollingId}
            </span>
          )}
        </div>

        {loading ? (
          <div className="p-8 text-center text-slate-400 text-sm">Cargando…</div>
        ) : runs.length === 0 ? (
          <EmptyState canExecute={canExecute} onNew={() => setShowRun(true)} />
        ) : (
          <div className="overflow-x-auto">
            <table className="table">
              <thead>
                <tr>
                  <th>Run</th>
                  <th>Usuario</th>
                  <th>Periodo</th>
                  <th>Generado</th>
                  <th>Estado</th>
                  <th>Conciliados</th>
                  <th>Múltiples</th>
                  <th>No concilia</th>
                  <th className="text-right">Δ vs corresp.</th>
                  <th className="text-right">Acciones</th>
                </tr>
              </thead>
              <tbody>
                {runs.map((r) => (
                  <tr key={r.id}>
                    <td className="font-mono text-xs">
                      #{r.id}
                      {r.served_from_cache_of && (
                        <span className="badge badge-info ml-1.5" title={`Servido por cache del run #${r.served_from_cache_of}`}>cache</span>
                      )}
                    </td>
                    <td className="text-slate-700">{r.user_email}</td>
                    <td className="text-xs text-slate-600 whitespace-nowrap">
                      {new Date(r.fecha_inicio).toLocaleDateString("es-CO")} – {formatPeriodEnd(r.fecha_fin)}
                    </td>
                    <td className="text-xs text-slate-600 whitespace-nowrap" title={r.finished_at || r.started_at}>
                      {formatRunDate(r.finished_at || r.started_at)}
                    </td>
                    <td><StatusBadge status={r.status} /></td>
                    <td className="text-emerald-700 font-medium">{r.total_conciliados}</td>
                    <td className="text-amber-700 font-medium">{r.total_multiples}</td>
                    <td className="text-rose-700 font-medium">{r.total_no_concilia}</td>
                    <td className="text-right font-mono text-xs">${Number(r.diferencia_internas_vs_corresp).toLocaleString()}</td>
                    <td className="text-right whitespace-nowrap">
                      {r.status === "OK" && (
                        <div className="inline-flex gap-1">
                          <button onClick={() => openDetail(r.id)} className="btn btn-ghost btn-sm" title="Ver detalle">
                            <IconEye size={14} />
                          </button>
                          {canDownload && r.excel_disponible && (
                            <button onClick={() => downloadExcel(r.id)} className="btn btn-ghost btn-sm" title="Descargar Excel">
                              <IconDownload size={14} />
                            </button>
                          )}
                        </div>
                      )}
                      {(r.status === "QUEUED" || r.status === "RUNNING") && (
                        <span className="text-xs text-slate-400 inline-flex items-center gap-1">
                          <span className="spinner" /> procesando
                        </span>
                      )}
                      {r.status === "ERROR" && (
                        <span className="badge badge-danger" title={r.error_message || ""}>error</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {showRun && <RunWizard onClose={() => setShowRun(false)} onSubmit={onSubmitRun} submitting={submittingRun} />}
      {selectedRun && (
        <RunDetailModal
          run={selectedRun}
          items={items}
          itemEstado={itemEstado}
          itemOrigen={itemOrigen}
          setItemEstado={setItemEstado}
          setItemOrigen={setItemOrigen}
          onDownload={() => downloadExcel(selectedRun.id)}
          canDownload={canDownload}
          onClose={() => setSelectedRun(null)}
        />
      )}
    </div>
  );
}

/* ============================================================
   Sub-componentes
============================================================ */

function UltimoRunKPIs({ run }: { run: Run }) {
  const total = run.total_corresponsales || 1;
  const pctCon = (run.total_conciliados / total) * 100;
  const pctMul = (run.total_multiples / total) * 100;
  const pctNo = (run.total_no_concilia / total) * 100;
  return (
    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
      <KPICard
        label="Pagos procesados"
        value={run.total_corresponsales.toLocaleString()}
        sub={`Run #${run.id} · ${new Date(run.started_at).toLocaleDateString("es-CO")}`}
        icon={<IconClock size={18} />}
        color="blue"
      />
      <KPICard
        label="Conciliados"
        value={run.total_conciliados.toLocaleString()}
        sub={`${pctCon.toFixed(1)}% del total`}
        icon={<IconCheck size={18} />}
        color="emerald"
        progress={pctCon}
      />
      <KPICard
        label="Múltiples"
        value={run.total_multiples.toLocaleString()}
        sub={`${pctMul.toFixed(1)}% requieren revisión`}
        icon={<IconAlert size={18} />}
        color="amber"
        progress={pctMul}
      />
      <KPICard
        label="No concilia"
        value={run.total_no_concilia.toLocaleString()}
        sub={`${pctNo.toFixed(1)}% sin contraparte`}
        icon={<IconX size={18} />}
        color="rose"
        progress={pctNo}
      />
    </div>
  );
}

function KPICard({
  label, value, sub, icon, color, progress,
}: {
  label: string; value: string; sub?: string;
  icon?: React.ReactNode;
  color: "blue" | "emerald" | "amber" | "rose";
  progress?: number;
}) {
  const colorClasses: Record<string, { bg: string; fg: string; bar: string }> = {
    blue:    { bg: "bg-blue-50",    fg: "text-blue-600",    bar: "bg-blue-500" },
    emerald: { bg: "bg-emerald-50", fg: "text-emerald-600", bar: "bg-emerald-500" },
    amber:   { bg: "bg-amber-50",   fg: "text-amber-600",   bar: "bg-amber-500" },
    rose:    { bg: "bg-rose-50",    fg: "text-rose-600",    bar: "bg-rose-500" },
  };
  const c = colorClasses[color];
  return (
    <div className="card card-pad relative overflow-hidden animate-fade-in">
      <div className="flex items-start justify-between mb-2">
        <span className="text-xs font-medium text-slate-500 uppercase tracking-wider">{label}</span>
        <span className={`p-1.5 rounded-lg ${c.bg} ${c.fg}`}>{icon}</span>
      </div>
      <div className="text-3xl font-bold text-slate-900 tabular-nums">{value}</div>
      {sub && <div className="text-xs text-slate-500 mt-1">{sub}</div>}
      {progress !== undefined && (
        <div className="mt-3 h-1.5 bg-slate-100 rounded-full overflow-hidden">
          <div className={`h-full ${c.bar} transition-all duration-500`} style={{ width: `${Math.min(100, progress)}%` }} />
        </div>
      )}
    </div>
  );
}

function formatRunDate(iso?: string | null) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return "—";
  return d.toLocaleString("es-CO", {
    day: "2-digit", month: "2-digit", year: "numeric",
    hour: "2-digit", minute: "2-digit",
  });
}

// fecha_fin se almacena como limite EXCLUSIVO (00:00 del dia siguiente al ultimo dia).
// Para mostrarle al usuario el ultimo dia inclusivo, restamos 1 dia.
function formatPeriodEnd(iso?: string | null) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return "—";
  d.setDate(d.getDate() - 1);
  return d.toLocaleDateString("es-CO");
}

function StatusBadge({ status }: { status: string }) {
  const map: Record<string, { cls: string; label: string }> = {
    QUEUED:  { cls: "badge-neutral", label: "En cola" },
    RUNNING: { cls: "badge-info",    label: "Procesando" },
    OK:      { cls: "badge-success", label: "Completado" },
    ERROR:   { cls: "badge-danger",  label: "Error" },
  };
  const m = map[status] || { cls: "badge-neutral", label: status };
  return <span className={`badge ${m.cls}`}>{m.label}</span>;
}

function EmptyState({ canExecute, onNew }: { canExecute: boolean; onNew: () => void }) {
  return (
    <div className="p-12 text-center">
      <div className="mx-auto w-16 h-16 rounded-2xl bg-blue-50 text-blue-600 grid place-items-center mb-4">
        <IconUpload size={28} />
      </div>
      <h3 className="text-lg font-semibold text-slate-900 mb-1">Aún no hay conciliaciones</h3>
      <p className="text-sm text-slate-500 max-w-md mx-auto mb-5">
        Carga los 3 archivos de corresponsales (PSE, EFECTY, 92380) y elige el rango de fechas.
        El sistema consulta las bases internas y genera el reporte completo.
      </p>
      {canExecute && (
        <button onClick={onNew} className="btn btn-primary">
          <IconPlus size={16} /> Crear primera ejecución
        </button>
      )}
    </div>
  );
}

/* ============================================================
   Wizard
============================================================ */
function RunWizard({ onClose, onSubmit, submitting }: { onClose: () => void; onSubmit: (e: FormEvent<HTMLFormElement>) => void; submitting: boolean }) {
  const [step, setStep] = useState(1);
  const [files, setFiles] = useState<{ pse?: File; efecty?: File; bancolombia_92380?: File }>({});

  const allFilesReady = Boolean(files.pse && files.efecty && files.bancolombia_92380);

  return (
    <Modal title="Nueva ejecución de conciliación" onClose={onClose} wide>
      {/* Stepper */}
      <div className="flex items-center justify-between mb-6">
        {[
          { n: 1, label: "Rango de fechas" },
          { n: 2, label: "Archivos" },
          { n: 3, label: "Notificación" },
        ].map((s, idx, arr) => (
          <div key={s.n} className="flex-1 flex items-center">
            <div className={`flex items-center gap-2 ${step >= s.n ? "text-blue-700" : "text-slate-400"}`}>
              <div className={`w-7 h-7 rounded-full grid place-items-center text-xs font-semibold border-2 transition
                ${step > s.n ? "bg-blue-600 border-blue-600 text-white" :
                  step === s.n ? "bg-white border-blue-600 text-blue-700" :
                  "bg-white border-slate-300 text-slate-400"}`}>
                {step > s.n ? <IconCheck size={14} /> : s.n}
              </div>
              <span className="text-xs font-medium hidden sm:inline">{s.label}</span>
            </div>
            {idx < arr.length - 1 && (
              <div className={`flex-1 h-0.5 mx-3 transition ${step > s.n ? "bg-blue-600" : "bg-slate-200"}`} />
            )}
          </div>
        ))}
      </div>

      <form onSubmit={onSubmit} encType="multipart/form-data" className="space-y-5">
        {/* STEP 1 */}
        <div className={step === 1 ? "block" : "hidden"}>
          <p className="text-sm text-slate-600 mb-4">
            Elige el rango de fechas a conciliar. El sistema consultará todas las bases internas (PHONE, TWIST 1.0, TW 2.0)
            y las cruzará con los archivos corresponsales que cargues a continuación.
          </p>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="label">Fecha inicio</label>
              <input type="date" name="fecha_inicio" required className="input" />
            </div>
            <div>
              <label className="label">Fecha fin</label>
              <input type="date" name="fecha_fin" required className="input" />
            </div>
          </div>
        </div>

        {/* STEP 2 */}
        <div className={step === 2 ? "block" : "hidden"}>
          <p className="text-sm text-slate-600 mb-4">Sube los 3 archivos en formato Excel (.xlsx).</p>
          <div className="space-y-3">
            <FileDrop label="PSE" hint="Pagos vía PSE (con CUS, valor, fecha, cédula)" name="pse"
              file={files.pse} onChange={(f) => setFiles((s) => ({ ...s, pse: f }))} />
            <FileDrop label="EFECTY" hint="Pagos por punto físico EFECTY" name="efecty"
              file={files.efecty} onChange={(f) => setFiles((s) => ({ ...s, efecty: f }))} />
            <FileDrop label="92380" hint="Bancolombia A la Mano (fecha en formato DDMMYYYY)" name="bancolombia_92380"
              file={files.bancolombia_92380} onChange={(f) => setFiles((s) => ({ ...s, bancolombia_92380: f }))} />
          </div>
        </div>

        {/* STEP 3 */}
        <div className={step === 3 ? "block" : "hidden"}>
          <p className="text-sm text-slate-600 mb-4">
            Opcionalmente, ingresa correos separados por coma para enviar el reporte automáticamente al terminar la ejecución.
          </p>
          <label className="label">Correos a notificar</label>
          <input name="notify_to" placeholder="usuario1@alocredit.co, usuario2@alocredit.co" className="input mb-4" />

          <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
            <label className="flex items-start gap-3 cursor-pointer">
              <input type="checkbox" name="force" value="true" className="mt-0.5 w-4 h-4 rounded" />
              <div className="flex-1">
                <div className="font-medium text-slate-900 text-sm">Forzar re-ejecución (ignorar cache)</div>
                <div className="text-xs text-slate-600 mt-0.5">
                  Por defecto, si ya existe un run con el mismo periodo y los mismos archivos, devolvemos ese resultado al instante.
                  Marca esto si quieres re-correr el motor contra las bases internas actuales.
                </div>
              </div>
            </label>
          </div>

          <p className="text-xs text-slate-400 mt-3">
            Si SMTP no está configurado, las notificaciones se ignoran silenciosamente y la ejecución sigue.
          </p>
        </div>

        <div className="flex justify-between items-center pt-5 border-t border-slate-200">
          <button type="button" onClick={onClose} className="btn btn-ghost">Cancelar</button>
          <div className="flex gap-2">
            {step > 1 && (
              <button type="button" onClick={() => setStep(step - 1)} className="btn btn-secondary">← Anterior</button>
            )}
            {step < 3 && (
              <button
                type="button"
                onClick={() => setStep(step + 1)}
                disabled={step === 2 && !allFilesReady}
                className="btn btn-primary"
              >
                Siguiente →
              </button>
            )}
            {step === 3 && (
              <button type="submit" className="btn btn-primary" disabled={submitting} aria-busy={submitting}>
                {submitting ? (
                  <><span className="spinner" /> Ejecutando…</>
                ) : (
                  <><IconUpload size={16} /> Ejecutar conciliación</>
                )}
              </button>
            )}
          </div>
        </div>
      </form>
    </Modal>
  );
}

function FileDrop({
  label, hint, name, file, onChange,
}: {
  label: string; hint: string; name: string; file?: File; onChange: (f?: File) => void;
}) {
  return (
    <label className={`block border-2 border-dashed rounded-xl p-4 transition cursor-pointer
      ${file ? "border-emerald-300 bg-emerald-50/50" : "border-slate-300 hover:border-blue-400 hover:bg-blue-50/30"}`}>
      <input
        type="file" name={name} accept=".xlsx,.xls" required
        className="sr-only"
        onChange={(e) => onChange(e.target.files?.[0])}
      />
      <div className="flex items-center gap-3">
        <div className={`w-10 h-10 rounded-lg grid place-items-center
          ${file ? "bg-emerald-100 text-emerald-700" : "bg-slate-100 text-slate-500"}`}>
          {file ? <IconCheck size={20} /> : <IconUpload size={18} />}
        </div>
        <div className="flex-1 min-w-0">
          <div className="font-medium text-sm text-slate-900">{label}</div>
          <div className="text-xs text-slate-500 truncate">{file ? file.name : hint}</div>
        </div>
        {file && (
          <span className="text-xs text-emerald-700 font-medium whitespace-nowrap">
            {(file.size / 1024).toFixed(1)} KB
          </span>
        )}
      </div>
    </label>
  );
}

/* ============================================================
   Detalle Run
============================================================ */
function RunDetailModal({
  run, items, itemEstado, itemOrigen, setItemEstado, setItemOrigen,
  onDownload, canDownload, onClose,
}: {
  run: RunDetail; items: Item[];
  itemEstado: string; itemOrigen: string;
  setItemEstado: (v: string) => void; setItemOrigen: (v: string) => void;
  onDownload: () => void; canDownload: boolean; onClose: () => void;
}) {
  return (
    <Modal
      title={`Detalle de Run #${run.id}`}
      onClose={onClose}
      wide
      actions={
        canDownload && run.excel_disponible
          ? <button onClick={onDownload} className="btn btn-primary btn-sm"><IconDownload size={14} /> Descargar Excel</button>
          : null
      }
    >
      <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-slate-600 mb-4">
        <span><b className="text-slate-700">Periodo:</b> {new Date(run.fecha_inicio).toLocaleDateString("es-CO")} – {formatPeriodEnd(run.fecha_fin)}</span>
        <span><b className="text-slate-700">Generado:</b> {formatRunDate(run.finished_at || run.started_at)}</span>
        {run.served_from_cache_of && (
          <span className="badge badge-info" title={`Servido por cache del run #${run.served_from_cache_of}`}>cache de #{run.served_from_cache_of}</span>
        )}
      </div>
      <DetailKPIs kpis={run.kpis} />

      <div className="flex items-center gap-2 mt-5 mb-3 flex-wrap">
        <IconFilter size={15} className="text-slate-400" />
        <span className="text-sm text-slate-600">Filtrar items:</span>
        <select value={itemEstado} onChange={(e) => setItemEstado(e.target.value)} className="input py-1 text-xs w-auto">
          <option value="">Todos los estados</option>
          <option value="No concilia">No concilia</option>
          <option value="Multiples">Múltiples</option>
        </select>
        <select value={itemOrigen} onChange={(e) => setItemOrigen(e.target.value)} className="input py-1 text-xs w-auto">
          <option value="">Todos los orígenes</option>
          <option value="PSE">PSE</option>
          <option value="EFECTY">EFECTY</option>
          <option value="92380">92380</option>
          <option value="PHONE">PHONE</option>
          <option value="TWIST1">TWIST 1</option>
          <option value="TW2">TW2</option>
        </select>
      </div>

      <div className="card overflow-hidden">
        <div className="overflow-x-auto max-h-[55vh]">
          <table className="table">
            <thead className="sticky top-0 z-10 bg-slate-50">
              <tr>
                <th>Origen</th><th>Estado</th><th>CUS</th><th>Cédula</th>
                <th className="text-right">Valor</th><th>Fecha</th>
                <th>Diagnóstico</th><th>Acción</th>
              </tr>
            </thead>
            <tbody>
              {items.map((it) => (
                <tr key={it.id}>
                  <td className="font-mono text-xs">{it.origen}</td>
                  <td>
                    <span className={`badge ${it.estado === "Multiples" ? "badge-warn" : "badge-danger"}`}>
                      {it.estado}
                    </span>
                  </td>
                  <td className="text-xs">{it.cus || "—"}</td>
                  <td className="text-xs">{it.cedula || "—"}</td>
                  <td className="text-right font-mono">${Number(it.valor).toLocaleString()}</td>
                  <td className="text-xs text-slate-500">{it.fecha}</td>
                  <td className="text-xs max-w-md">{it.diagnostico}</td>
                  <td className="text-xs text-slate-500 max-w-md">{it.accion}</td>
                </tr>
              ))}
              {items.length === 0 && (
                <tr><td colSpan={8} className="text-center text-slate-400 py-8">Sin items para los filtros aplicados</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </Modal>
  );
}

function DetailKPIs({ kpis }: { kpis: any }) {
  if (!kpis) return null;
  const provs = kpis.proveedores || [];
  return (
    <div>
      <h3 className="text-sm font-semibold text-slate-700 mb-3 uppercase tracking-wider">Proveedores</h3>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3 mb-5">
        {provs.map((p: any) => <ProviderDonut key={p.proveedor} prov={p} />)}
      </div>
    </div>
  );
}

function ProviderDonut({ prov }: { prov: any }) {
  const total = prov.total || 1;
  const conPct = (prov.conciliados / total) * 100;
  const mulPct = (prov.multiples / total) * 100;
  const noPct = (prov.no_concilia / total) * 100;
  // SVG donut
  const r = 36, c = 2 * Math.PI * r;
  const conLen = (conPct / 100) * c;
  const mulLen = (mulPct / 100) * c;
  const noLen = (noPct / 100) * c;
  return (
    <div className="card card-pad flex items-center gap-4">
      <svg width="90" height="90" viewBox="0 0 90 90" className="flex-shrink-0">
        <circle cx="45" cy="45" r={r} fill="none" stroke="#e2e8f0" strokeWidth="10" />
        {/* conciliado */}
        <circle cx="45" cy="45" r={r} fill="none" stroke="#10b981" strokeWidth="10"
          strokeDasharray={`${conLen} ${c}`} strokeDashoffset="0" transform="rotate(-90 45 45)" strokeLinecap="butt" />
        {/* multiples */}
        <circle cx="45" cy="45" r={r} fill="none" stroke="#f59e0b" strokeWidth="10"
          strokeDasharray={`${mulLen} ${c}`} strokeDashoffset={-conLen} transform="rotate(-90 45 45)" />
        {/* no concilia */}
        <circle cx="45" cy="45" r={r} fill="none" stroke="#ef4444" strokeWidth="10"
          strokeDasharray={`${noLen} ${c}`} strokeDashoffset={-(conLen + mulLen)} transform="rotate(-90 45 45)" />
        <text x="45" y="42" textAnchor="middle" fontSize="14" fontWeight="700" fill="#0f172a">{conPct.toFixed(0)}%</text>
        <text x="45" y="55" textAnchor="middle" fontSize="9" fill="#64748b">conc.</text>
      </svg>
      <div className="flex-1 min-w-0">
        <div className="font-semibold text-slate-900">{prov.proveedor}</div>
        <div className="text-xs text-slate-500 mb-2">{prov.total} pagos · ${Number(prov.valor_total).toLocaleString()}</div>
        <div className="space-y-0.5 text-xs">
          <DonutLegend color="bg-emerald-500" label="Conciliado" value={prov.conciliados} />
          <DonutLegend color="bg-amber-500" label="Múltiples" value={prov.multiples} />
          <DonutLegend color="bg-rose-500" label="No concilia" value={prov.no_concilia} />
        </div>
      </div>
    </div>
  );
}

function DonutLegend({ color, label, value }: { color: string; label: string; value: number }) {
  return (
    <div className="flex items-center gap-2">
      <span className={`w-2 h-2 rounded-full ${color}`} />
      <span className="text-slate-600">{label}</span>
      <span className="ml-auto font-medium text-slate-900 tabular-nums">{value}</span>
    </div>
  );
}

function Modal({
  title, onClose, children, wide = false, actions,
}: {
  title: string; onClose: () => void; children: React.ReactNode; wide?: boolean; actions?: React.ReactNode;
}) {
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-slate-900/50 backdrop-blur-sm p-4 animate-fade-in">
      <div className={`bg-white rounded-2xl shadow-xl w-full ${wide ? "max-w-6xl" : "max-w-md"} max-h-[92vh] overflow-hidden flex flex-col animate-scale-in`}>
        <div className="flex justify-between items-center px-6 py-4 border-b border-slate-200">
          <h2 className="text-lg font-semibold text-slate-900">{title}</h2>
          <div className="flex items-center gap-2">
            {actions}
            <button onClick={onClose} className="btn btn-ghost btn-sm" aria-label="Cerrar"><IconX size={16} /></button>
          </div>
        </div>
        <div className="flex-1 overflow-y-auto p-6">
          {children}
        </div>
      </div>
    </div>
  );
}
