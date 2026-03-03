"use client";
import React, { useState, useEffect } from 'react';

export default function DashboardPage() {
  const [loading, setLoading] = useState(false);
  const [history, setHistory] = useState<any[]>([]);
  const [page, setPage] = useState(1);
  const [totalItems, setTotalItems] = useState(0);
  const [globalStats, setGlobalStats] = useState({ total_ejecuciones: 0, total_exitosos: 0, total_diferencias: 0 });
  const [isDetailModalOpen, setDetailModalOpen] = useState(false);
  const [selectedDetails, setSelectedDetails] = useState<any[]>([]);
  const [selectedDetailSummary, setSelectedDetailSummary] = useState<any>(null);
  const [isManualExecuteModalOpen, setManualExecuteModalOpen] = useState(false);
  const [rules, setRules] = useState<any[]>([]);

  // Filter States
  const [filterCruce, setFilterCruce] = useState<string>('');
  const [filterEstado, setFilterEstado] = useState<string>('');
  const [filterFechaInicio, setFilterFechaInicio] = useState<string>('');
  const [filterFechaFin, setFilterFechaFin] = useState<string>('');

  const fetchHistory = async (pageToFetch = 1) => {
    try {
      let url = `${process.env.NEXT_PUBLIC_API_URL}/api/v1/conciliation/history?page=${pageToFetch}&size=10`;

      if (filterCruce) url += `&cruce=${encodeURIComponent(filterCruce)}`;
      if (filterEstado && filterEstado !== 'Todos') url += `&estado=${encodeURIComponent(filterEstado)}`;
      if (filterFechaInicio) url += `&fecha_inicio=${encodeURIComponent(new Date(filterFechaInicio + 'T00:00:00').toISOString())}`;
      if (filterFechaFin) url += `&fecha_fin=${encodeURIComponent(new Date(filterFechaFin + 'T23:59:59').toISOString())}`;

      const res = await fetch(url);
      if (res.ok) {
        const data = await res.json();
        setHistory(data.items || []);
        setTotalItems(data.total || 0);
        setPage(data.page || 1);
        if (data.global_stats) {
          setGlobalStats(data.global_stats);
        }
      }
    } catch (err) {
      console.error("Error fetching history:", err);
    }
  };

  const fetchRules = async () => {
    try {
      const res = await fetch(`${process.env.NEXT_PUBLIC_API_URL}/api/v1/conciliation/rules`);
      if (res.ok) setRules(await res.json());
    } catch (err) {
      console.error("Error fetching rules:", err);
    }
  };

  useEffect(() => {
    fetchHistory(1);
  }, [filterCruce, filterEstado, filterFechaInicio, filterFechaFin]);

  useEffect(() => {
    fetchRules();
  }, []);

  const clearFilters = () => {
    setFilterCruce('');
    setFilterEstado('');
    setFilterFechaInicio('');
    setFilterFechaFin('');
  };

  const openManualExecuteModal = () => setManualExecuteModalOpen(true);

  const submitManualExecute = async (e: React.FormEvent) => {
    e.preventDefault();
    setManualExecuteModalOpen(false);
    setLoading(true);

    const formData = new FormData(e.target as HTMLFormElement);
    const ruleId = formData.get('rule_id');
    const startDate = formData.get('start_date') as string;
    const endDate = formData.get('end_date') as string;

    if (!ruleId) {
      alert("Debes seleccionar una regla.");
      setLoading(false);
      return;
    }

    let url = `${process.env.NEXT_PUBLIC_API_URL}/api/v1/conciliation/execute/${ruleId}`;

    // Add query parameters for explicit datetimes
    const params = new URLSearchParams();
    if (startDate) params.append('start_date', new Date(startDate).toISOString());
    if (endDate) params.append('end_date', new Date(endDate).toISOString());

    if (params.toString()) {
      url += `?${params.toString()}`;
    }

    try {
      const res = await fetch(url, {
        method: "POST"
      });

      if (res.ok) {
        const data = await res.json();
        if (data.summary?.total_registros_a === 0 && data.summary?.total_registros_b === 0) {
          alert(`⚠️ Para el lapso seleccionado no hay registros en las fuentes A o B.\n\nMensaje: ${data.message}`);
        } else {
          alert(`¡Cruce Exitoso!\n${data.message}\n\nResumen:\n- Registros totales A: ${data.summary?.total_registros_a || 0}\n- Registros totales B: ${data.summary?.total_registros_b || 0}\n- Exitosos: ${data.summary?.total_exitosos || 0}\n- Diferencias: ${data.summary?.total_diferencias || 0}`);
        }
        fetchHistory(1); // Refresh table
      } else {
        const errorData = await res.json();
        alert(`Error al ejecutar: ${errorData.detail || 'Fallo desconocido'}`);
      }
    } catch (err) {
      console.error(err);
      alert("Error de red intentando contactar al backend orquestador.");
    } finally {
      setLoading(false);
    }
  };

  const handleVerDetalle = async (id: number) => {
    try {
      const res = await fetch(`${process.env.NEXT_PUBLIC_API_URL}/api/v1/conciliation/history/${id}`);
      if (res.ok) {
        const data = await res.json();
        setSelectedDetails(data.detalles || []);
        setSelectedDetailSummary(data);
        setDetailModalOpen(true);
      } else {
        alert("Error al cargar los detalles.");
      }
    } catch (err) {
      console.error("Error fetching detail:", err);
      alert("Error de red al intentar descargar detalles.");
    }
  };

  const totalCruces = globalStats.total_ejecuciones;
  const totalExitosos = globalStats.total_exitosos;
  const totalDiferencias = globalStats.total_diferencias;

  return (
    <div className="max-w-[85rem] px-4 py-10 sm:px-6 lg:px-8 lg:py-14 mx-auto font-sans">
      {/* Header Section */}
      <header className="flex flex-col md:flex-row md:items-center justify-between mb-8 gap-4">
        <div>
          <h1 className="text-2xl font-bold text-gray-900 dark:text-white">Panel de Conciliaciones</h1>
          <p className="text-sm text-gray-500 dark:text-gray-400 mt-1">Resumen y estado de los cruces transaccionales del día.</p>
        </div>
        <div className="flex items-center gap-3">
          <div className="relative">
            <svg className="absolute left-3 top-2.5 text-gray-400 size-4" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><circle cx="11" cy="11" r="8" /><path d="m21 21-4.3-4.3" /></svg>
            <input className="pl-10 pr-4 py-2 rounded-lg border border-gray-200 dark:border-gray-700 bg-white dark:bg-neutral-800 text-sm focus:ring-2 focus:ring-blue-600 focus:border-transparent outline-none w-full md:w-64 transition-all dark:text-white" placeholder="Buscar..." type="text" />
          </div>
        </div>
      </header>

      {/* Stats Grid */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-6 mb-8">
        <div className="bg-white dark:bg-neutral-800 p-6 rounded-xl shadow-sm border border-gray-200 dark:border-neutral-700 hover:shadow-md transition-shadow duration-200">
          <div className="flex justify-between items-start mb-4">
            <h3 className="text-xs font-semibold text-gray-500 dark:text-gray-400 uppercase tracking-wider">Últimos Cruces (Histórico)</h3>
            <div className="p-2 bg-blue-50 dark:bg-blue-900/20 rounded-lg text-blue-600 dark:text-blue-500">
              <svg className="size-5" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M16 3h5v5" /><path d="M8 3H3v5" /><path d="M12 22v-8.3a4 4 0 0 0-1.172-2.872L3 3" /><path d="m15 9 6-6" /></svg>
            </div>
          </div>
          <div className="flex items-end gap-2">
            <span className="text-3xl font-bold text-gray-900 dark:text-white">{totalCruces}</span>
            <span className="text-sm text-gray-500 dark:text-neutral-400 mb-1">ejecuciones</span>
          </div>
        </div>

        <div className="bg-white dark:bg-neutral-800 p-6 rounded-xl shadow-sm border border-gray-200 dark:border-neutral-700 hover:shadow-md transition-shadow duration-200">
          <div className="flex justify-between items-start mb-4">
            <h3 className="text-xs font-semibold text-gray-500 dark:text-gray-400 uppercase tracking-wider">Transacciones Exitosas</h3>
            <div className="p-2 bg-green-50 dark:bg-green-900/20 rounded-lg text-green-600 dark:text-green-500">
              <svg className="size-5" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14" /><polyline points="22 4 12 14.01 9 11.01" /></svg>
            </div>
          </div>
          <div className="flex items-end gap-2">
            <span className="text-3xl font-bold text-green-600 dark:text-green-500">{totalExitosos.toLocaleString()}</span>
            <span className="text-sm text-green-600 dark:text-green-400 font-medium mb-1 bg-green-100 dark:bg-green-900/30 px-2 py-0.5 rounded text-xs">+100%</span>
          </div>
        </div>

        <div className="bg-white dark:bg-neutral-800 p-6 rounded-xl shadow-sm border border-gray-200 dark:border-neutral-700 hover:shadow-md transition-shadow duration-200">
          <div className="flex justify-between items-start mb-4">
            <h3 className="text-xs font-semibold text-gray-500 dark:text-gray-400 uppercase tracking-wider">Diferencias Detectadas</h3>
            <div className="p-2 bg-red-50 dark:bg-red-900/20 rounded-lg text-red-600 dark:text-red-500">
              <svg className="size-5" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z" /><path d="M12 9v4" /><path d="M12 17h.01" /></svg>
            </div>
          </div>
          <div className="flex items-end gap-2">
            <span className="text-3xl font-bold text-red-600 dark:text-red-500">{totalDiferencias.toLocaleString()}</span>
            <span className="text-sm text-gray-500 dark:text-neutral-400 mb-1">pendientes de revisión</span>
          </div>
        </div>
      </div>

      {/* Filters Section */}
      <div className="bg-white border border-gray-200 shadow-sm rounded-xl p-5 mb-6 dark:bg-neutral-800 dark:border-neutral-700">
        <div className="flex flex-col md:flex-row gap-4 items-end">
          <div className="w-full md:w-1/4">
            <label className="block text-sm font-medium mb-2 dark:text-white">Cruce (Regla)</label>
            <select
              title="Filtrar por Cruce"
              value={filterCruce}
              onChange={(e) => setFilterCruce(e.target.value)}
              className="py-2.5 px-3 block w-full border-gray-200 rounded-lg text-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-neutral-900 dark:border-neutral-700 dark:text-neutral-400 border"
            >
              <option value="">Todos los cruces</option>
              {rules.map(r => (
                <option key={r.id} value={r.nombre}>{r.nombre}</option>
              ))}
            </select>
          </div>

          <div className="w-full md:w-1/4">
            <label className="block text-sm font-medium mb-2 dark:text-white">Estado</label>
            <select
              title="Filtrar por Estado"
              value={filterEstado}
              onChange={(e) => setFilterEstado(e.target.value)}
              className="py-2.5 px-3 block w-full border-gray-200 rounded-lg text-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-neutral-900 dark:border-neutral-700 dark:text-neutral-400 border"
            >
              <option value="">Todos</option>
              <option value="Exitoso">Exitoso</option>
              <option value="Con Diferencias">Con Diferencias</option>
            </select>
          </div>

          <div className="w-full md:w-1/4">
            <label className="block text-sm font-medium mb-2 dark:text-white">Desde</label>
            <input
              type="date"
              title="Fecha Inicio"
              value={filterFechaInicio}
              onChange={(e) => setFilterFechaInicio(e.target.value)}
              className="py-2.5 px-3 block w-full border-gray-200 rounded-lg text-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-neutral-900 dark:border-neutral-700 dark:text-neutral-400 border"
            />
          </div>

          <div className="w-full md:w-1/4">
            <label className="block text-sm font-medium mb-2 dark:text-white">Hasta</label>
            <input
              type="date"
              title="Fecha Fin"
              value={filterFechaFin}
              onChange={(e) => setFilterFechaFin(e.target.value)}
              className="py-2.5 px-3 block w-full border-gray-200 rounded-lg text-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-neutral-900 dark:border-neutral-700 dark:text-neutral-400 border"
            />
          </div>

          <div className="pb-1">
            <button
              onClick={clearFilters}
              type="button"
              className="py-2.5 px-4 inline-flex items-center gap-x-2 text-sm font-medium rounded-lg border border-gray-200 text-gray-800 hover:bg-gray-100 dark:border-neutral-700 dark:text-neutral-300 dark:hover:bg-neutral-800 transition-colors"
            >
              Limpiar
            </button>
          </div>
        </div>
      </div>

      {/* Table Section */}
      <div className="bg-white dark:bg-neutral-800 rounded-xl shadow-sm border border-gray-200 dark:border-neutral-700 overflow-hidden">
        <div className="px-6 py-5 border-b border-gray-200 dark:border-neutral-700 flex flex-col sm:flex-row justify-between items-center gap-4">
          <h2 className="text-lg font-bold text-gray-900 dark:text-white flex items-center gap-2">
            <svg className="size-5 text-gray-400" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><rect width="18" height="18" x="3" y="3" rx="2" /><path d="M21 9H3" /><path d="M9 21V9" /></svg>
            Últimas Ejecuciones
          </h2>
          <button onClick={openManualExecuteModal} disabled={loading} className="bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded-lg text-sm font-medium flex items-center gap-2 transition-colors shadow-sm disabled:opacity-50">
            <svg className={`size-4 ${loading ? 'animate-spin' : ''}`} xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><polygon points="5 3 19 12 5 21 5 3" /></svg>
            {loading ? 'Ejecutando...' : 'Ejecutar Cruce Manual'}
          </button>
        </div>

        <div className="overflow-x-auto">
          <table className="min-w-full text-left text-sm">
            <thead className="bg-gray-50 dark:bg-neutral-800/50 text-gray-500 dark:text-neutral-400 uppercase text-xs font-semibold tracking-wider">
              <tr>
                <th scope="col" className="px-6 py-4">Nombre Cruce</th>
                <th scope="col" className="px-6 py-4">Fecha Ejec.</th>
                <th scope="col" className="px-6 py-4 text-center">T. Exitosas</th>
                <th scope="col" className="px-6 py-4 text-center">Diferencias</th>
                <th scope="col" className="px-6 py-4">Estado</th>
                <th scope="col" className="px-6 py-4 text-right">Acciones</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-200 dark:divide-neutral-700">
              {history.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-6 py-8 text-center text-sm text-gray-500">
                    No hay ejecuciones registradas en la base de datos.
                  </td>
                </tr>
              ) : (
                history.map((row) => (
                  <tr key={row.id} className="hover:bg-gray-50 dark:hover:bg-neutral-800/50 transition-colors group">
                    <td className="px-6 py-4 font-medium text-gray-900 dark:text-white whitespace-nowrap">
                      {row.nombre_cruce}
                    </td>
                    <td className="px-6 py-4 text-gray-500 dark:text-neutral-400 whitespace-nowrap">
                      {new Date(row.fecha_ejecucion).toLocaleString()}
                    </td>
                    <td className="px-6 py-4 text-center">
                      <span className="bg-blue-100 text-blue-700 dark:bg-blue-900/30 dark:text-blue-300 px-2.5 py-1 rounded font-semibold text-xs">
                        {row.total_exitosos.toLocaleString()}
                      </span>
                    </td>
                    <td className="px-6 py-4 text-center">
                      {row.total_diferencias === 0 ? (
                        <span className="text-gray-400 font-medium">0</span>
                      ) : (
                        <span className="text-red-500 font-semibold">{row.total_diferencias.toLocaleString()}</span>
                      )}
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap">
                      {row.total_diferencias === 0 ? (
                        <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-medium bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-300 border border-green-200 dark:border-green-800/50">
                          <span className="w-1.5 h-1.5 rounded-full bg-green-500"></span>
                          Completado
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-medium bg-yellow-100 text-yellow-800 dark:bg-yellow-900/30 dark:text-yellow-300 border border-yellow-200 dark:border-yellow-800/50">
                          <span className="w-1.5 h-1.5 rounded-full bg-yellow-500"></span>
                          Con Diferencias
                        </span>
                      )}
                    </td>
                    <td className="px-6 py-4 text-right">
                      <button onClick={() => handleVerDetalle(row.id)} className="text-blue-600 hover:text-blue-700 dark:text-blue-500 dark:hover:text-blue-400 font-medium text-xs uppercase tracking-wide">
                        Ver Detalle
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
        {totalItems > 0 && (
          <div className="px-6 py-4 border-t border-gray-200 dark:border-neutral-700 flex items-center justify-between">
            <span className="text-sm text-gray-500 dark:text-neutral-400">
              Mostrando <span className="font-medium text-gray-900 dark:text-white">{(page - 1) * 10 + 1}</span> a <span className="font-medium text-gray-900 dark:text-white">{Math.min(page * 10, totalItems)}</span> de <span className="font-medium text-gray-900 dark:text-white">{totalItems}</span> resultados
            </span>
            <div className="flex gap-2">
              <button disabled={page === 1} onClick={() => fetchHistory(page - 1)} className="px-3 py-1 text-sm border border-gray-300 dark:border-neutral-600 rounded text-gray-500 dark:text-neutral-400 bg-gray-50 dark:bg-neutral-800 disabled:opacity-50 hover:bg-gray-100 dark:hover:bg-neutral-700 transition">Anterior</button>
              <button disabled={page * 10 >= totalItems} onClick={() => fetchHistory(page + 1)} className="px-3 py-1 text-sm border border-gray-300 dark:border-neutral-600 rounded text-gray-500 dark:text-neutral-400 bg-gray-50 dark:bg-neutral-800 disabled:opacity-50 hover:bg-gray-100 dark:hover:bg-neutral-700 transition">Siguiente</button>
            </div>
          </div>
        )}
      </div>

      {/* Detail Modal Overlay */}
      {isDetailModalOpen && (
        <div className="fixed inset-0 z-50 flex bg-white dark:bg-neutral-900 overflow-y-auto w-full h-full animate-in fade-in zoom-in-95 duration-200">
          <div className="w-full h-full flex flex-col">
            <div className="flex justify-between items-center py-4 px-6 border-b dark:border-neutral-700 flex-none bg-white dark:bg-neutral-900">
              <h3 className="font-bold text-gray-800 dark:text-white flex items-center gap-2">
                Detalle de Ejecución: <span className="text-blue-600">{selectedDetailSummary?.nombre_cruce}</span>
              </h3>
              <button onClick={() => setDetailModalOpen(false)} className="size-8 inline-flex justify-center items-center gap-x-2 rounded-full border border-transparent bg-gray-100 text-gray-800 hover:bg-gray-200 dark:bg-neutral-700 dark:hover:bg-neutral-600 dark:text-neutral-400">
                <span className="sr-only">Close</span>
                <svg className="flex-shrink-0 size-4" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M18 6 6 18" /><path d="m6 6 12 12" /></svg>
              </button>
            </div>

            <div className="p-4 overflow-y-auto flex-1">
              <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6 text-sm">
                <div className="bg-gray-50 dark:bg-neutral-900/50 p-3 rounded-lg border border-gray-100 dark:border-neutral-700 text-center">
                  <p className="text-gray-500 dark:text-gray-400 font-medium">Leídos en A</p>
                  <p className="font-bold text-lg dark:text-white">{selectedDetailSummary?.total_registros_a}</p>
                </div>
                <div className="bg-gray-50 dark:bg-neutral-900/50 p-3 rounded-lg border border-gray-100 dark:border-neutral-700 text-center">
                  <p className="text-gray-500 dark:text-gray-400 font-medium">Leídos en B</p>
                  <p className="font-bold text-lg dark:text-white">{selectedDetailSummary?.total_registros_b}</p>
                </div>
                <div className="bg-red-50 dark:bg-red-900/20 p-3 rounded-lg border border-red-100 dark:border-red-900/50 text-center">
                  <p className="text-red-500 dark:text-red-400 font-medium">Faltantes en A</p>
                  <p className="font-bold text-lg text-red-600 dark:text-red-500">{selectedDetailSummary?.total_faltantes_a}</p>
                </div>
                <div className="bg-red-50 dark:bg-red-900/20 p-3 rounded-lg border border-red-100 dark:border-red-900/50 text-center">
                  <p className="text-red-500 dark:text-red-400 font-medium">Faltantes en B</p>
                  <p className="font-bold text-lg text-red-600 dark:text-red-500">{selectedDetailSummary?.total_faltantes_b}</p>
                </div>
              </div>

              {selectedDetails.length === 0 ? (
                <div className="text-center py-8 text-gray-500 dark:text-gray-400 bg-gray-50 dark:bg-neutral-900/50 rounded-lg">No hay detalles fila a fila para mostrar.</div>
              ) : (
                <div className="overflow-x-auto border border-gray-200 dark:border-neutral-700 rounded-lg">
                  <table className="w-full text-left border-collapse">
                    <thead className="bg-slate-50 dark:bg-slate-900/50">
                      <tr>
                        <th scope="col" className="px-6 py-4 text-xs font-bold text-slate-400 uppercase tracking-widest border-b border-slate-200 dark:border-slate-700">Ref.</th>
                        <th scope="col" className="px-6 py-4 text-xs font-bold text-slate-400 uppercase tracking-widest border-b border-slate-200 dark:border-slate-700 w-1/3">
                          <div className="flex items-center gap-2">
                            <div className="size-2 rounded-full bg-blue-500"></div>
                            Origen A
                          </div>
                        </th>
                        <th scope="col" className="px-6 py-4 text-xs font-bold text-slate-400 uppercase tracking-widest border-b border-slate-200 dark:border-slate-700 w-1/3">
                          <div className="flex items-center gap-2">
                            <div className="size-2 rounded-full bg-purple-500"></div>
                            Origen B
                          </div>
                        </th>
                        <th scope="col" className="px-6 py-4 text-xs font-bold text-slate-400 uppercase tracking-widest border-b border-slate-200 dark:border-slate-700 text-center">Estado</th>
                        <th scope="col" className="px-6 py-4 text-xs font-bold text-slate-400 uppercase tracking-widest border-b border-slate-200 dark:border-slate-700">Detalles</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
                      {selectedDetails.map((det, index) => {
                        const isMatch = det.estado === 'EXITOSO';
                        const rowClass = isMatch
                          ? "bg-green-50/10 hover:bg-green-50/30 dark:hover:bg-green-900/5 border-l-4 border-l-green-500 transition-colors"
                          : "bg-red-50/10 hover:bg-red-50/30 dark:hover:bg-red-900/5 border-l-4 border-red-500 transition-colors";

                        return (
                          <tr key={index} className={rowClass}>
                            <td className="px-6 py-5 font-semibold text-slate-700 dark:text-slate-200">{index + 1}</td>
                            <td className="px-6 py-5 font-mono text-sm">
                              {det.id_origen_a ? (
                                <span className={!isMatch && det.estado === 'FALTANTE_EN_B' ? "font-bold text-slate-900 dark:text-white" : "text-slate-600 dark:text-slate-400"}>{det.id_origen_a}</span>
                              ) : (
                                <span className="text-slate-400 italic">Sin par registrado</span>
                              )}
                            </td>
                            <td className="px-6 py-5 font-mono text-sm">
                              {det.id_origen_b ? (
                                <span className={!isMatch && det.estado === 'FALTANTE_EN_A' ? "font-bold text-slate-900 dark:text-white" : "text-slate-600 dark:text-slate-400"}>{det.id_origen_b}</span>
                              ) : (
                                <span className="text-slate-400 italic">Sin par registrado</span>
                              )}
                            </td>
                            <td className="px-6 py-5 text-center">
                              {det.estado === 'EXITOSO' && <span className="inline-flex items-center gap-1.5 py-1 px-2.5 rounded-full text-xs font-medium bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-500">EXITOSO</span>}
                              {det.estado === 'FALLIDO_MONTO' && <span className="inline-flex items-center gap-1.5 py-1 px-2.5 rounded-full text-xs font-medium bg-yellow-100 text-yellow-800 dark:bg-yellow-900/30 dark:text-yellow-500">FALLO MONTO</span>}
                              {det.estado === 'FALTANTE_EN_A' && <span className="inline-flex items-center gap-1.5 py-1 px-2.5 rounded-full text-xs font-medium bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-500">FALTA EN A</span>}
                              {det.estado === 'FALTANTE_EN_B' && <span className="inline-flex items-center gap-1.5 py-1 px-2.5 rounded-full text-xs font-medium bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-500">FALTA EN B</span>}
                              {det.estado === 'LLAVE_FALTANTE_A' && <span className="inline-flex items-center gap-1.5 py-1 px-2.5 rounded-full text-xs font-medium bg-orange-100 text-orange-800 dark:bg-orange-900/30 dark:text-orange-500">SIN LLAVE EN A</span>}
                              {det.estado === 'LLAVE_FALTANTE_B' && <span className="inline-flex items-center gap-1.5 py-1 px-2.5 rounded-full text-xs font-medium bg-orange-100 text-orange-800 dark:bg-orange-900/30 dark:text-orange-500">SIN LLAVE EN B</span>}
                            </td>
                            <td className="px-6 py-5 text-xs text-slate-500">
                              {det.diferencia !== null && <span className="block font-bold text-slate-900 dark:text-white mb-1">Dif: {det.diferencia}</span>}
                              {det.detalle}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
            <div className="py-3 px-4 border-t dark:border-neutral-700 flex justify-end flex-none bg-gray-50 dark:bg-neutral-800 rounded-b-xl">
              <button onClick={() => setDetailModalOpen(false)} className="py-2 px-4 inline-flex items-center gap-x-2 text-sm font-medium rounded-lg border border-gray-200 bg-white text-gray-800 shadow-sm hover:bg-gray-50 dark:bg-neutral-900 dark:border-neutral-700 dark:text-white dark:hover:bg-neutral-800">
                Cerrar
              </button>
            </div>
          </div>
        </div>
      )}
      {/* Manual Execute Modal Overlay */}
      {isManualExecuteModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-gray-900 bg-opacity-50 px-4 py-6 sm:px-0">
          <div className="bg-white rounded-xl shadow-lg w-full max-w-sm dark:bg-neutral-800 dark:border dark:border-neutral-700 animate-in fade-in zoom-in-95 duration-200">
            <div className="flex justify-between items-center py-3 px-4 border-b dark:border-neutral-700">
              <h3 className="font-bold text-gray-800 dark:text-white">Cruce Manual</h3>
              <button onClick={() => setManualExecuteModalOpen(false)} className="size-8 inline-flex justify-center items-center gap-x-2 rounded-full border border-transparent bg-gray-100 text-gray-800 hover:bg-gray-200 dark:bg-neutral-700 dark:hover:bg-neutral-600 dark:text-neutral-400">
                <span className="sr-only">Close</span>
                <svg className="flex-shrink-0 size-4" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M18 6 6 18" /><path d="m6 6 12 12" /></svg>
              </button>
            </div>
            <div className="p-4">
              <form onSubmit={submitManualExecute}>
                <div className="space-y-4">
                  <div>
                    <label htmlFor="manual_rule_id" className="block text-sm font-medium mb-2 dark:text-white">Regla a Ejecutar</label>
                    <select id="manual_rule_id" name="rule_id" required defaultValue="" className="py-2.5 px-3 block w-full border-gray-200 rounded-lg text-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-neutral-900 dark:border-neutral-700 dark:text-neutral-400 border" title="Selecciona la regla a ejecutar para el cruce manual">
                      <option value="" disabled>Selecciona una regla configurada</option>
                      {rules.map(r => (
                        <option key={r.id} value={r.id}>{r.nombre}</option>
                      ))}
                    </select>
                  </div>
                  <p className="text-sm text-gray-500 dark:text-gray-400 border-t pt-4 dark:border-neutral-700">Selecciona el rango de tiempo específico a conciliar. Si lo dejas vacío, se usará el de la regla automática.</p>
                  <div className="grid grid-cols-2 gap-4">
                    <div>
                      <label htmlFor="manual_start_date" className="block text-sm font-medium mb-2 dark:text-white">Desde (Hora)</label>
                      <input id="manual_start_date" name="start_date" type="datetime-local" className="py-2.5 px-3 block w-full border-gray-200 rounded-lg text-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-neutral-900 dark:border-neutral-700 dark:text-neutral-400 border" title="Fecha y hora de inicio" />
                    </div>
                    <div>
                      <label htmlFor="manual_end_date" className="block text-sm font-medium mb-2 dark:text-white">Hasta (Hora)</label>
                      <input id="manual_end_date" name="end_date" type="datetime-local" className="py-2.5 px-3 block w-full border-gray-200 rounded-lg text-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-neutral-900 dark:border-neutral-700 dark:text-neutral-400 border" title="Fecha y hora de finalización" />
                    </div>
                  </div>
                </div>
                <div className="mt-6 flex justify-end gap-x-2">
                  <button type="button" onClick={() => setManualExecuteModalOpen(false)} className="py-2 px-3 inline-flex items-center gap-x-2 text-sm font-medium rounded-lg border border-gray-200 bg-white text-gray-800 shadow-sm hover:bg-gray-50 dark:bg-neutral-900 dark:border-neutral-700 dark:text-white dark:hover:bg-neutral-800">
                    Cancelar
                  </button>
                  <button type="submit" disabled={loading} className="py-2 px-3 inline-flex items-center gap-x-2 text-sm font-semibold rounded-lg border border-transparent bg-blue-600 text-white hover:bg-blue-700 disabled:opacity-50">
                    {loading ? 'Ejecutando...' : 'Iniciar Cruce'}
                  </button>
                </div>
              </form>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
