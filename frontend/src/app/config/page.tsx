"use client";
import React, { useState, useEffect } from 'react';

export default function ConfigPage() {
    const [sources, setSources] = useState<any[]>([]);
    const [rules, setRules] = useState<any[]>([]);
    const [loading, setLoading] = useState(true);

    const fetchData = async () => {
        setLoading(true);
        try {
            const [sourcesRes, rulesRes] = await Promise.all([
                fetch(`${process.env.NEXT_PUBLIC_API_URL}/api/v1/conciliation/sources`),
                fetch(`${process.env.NEXT_PUBLIC_API_URL}/api/v1/conciliation/rules`)
            ]);

            if (sourcesRes.ok) setSources(await sourcesRes.json());
            if (rulesRes.ok) setRules(await rulesRes.json());
        } catch (error) {
            console.error("Error fetching config data:", error);
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        fetchData();
    }, []);

    // UI state
    const [isSourceModalOpen, setSourceModalOpen] = useState(false);
    const [editingSource, setEditingSource] = useState<any>(null);
    const [testConnectionStatus, setTestConnectionStatus] = useState<{ loading: boolean, message: string | null, error: boolean }>({ loading: false, message: null, error: false });
    const [uploadingFile, setUploadingFile] = useState(false);

    const [isRuleModalOpen, setRuleModalOpen] = useState(false);
    const [editingRule, setEditingRule] = useState<any>(null);

    const openSourceModal = (source: any = null) => {
        setEditingSource(source);
        setTestConnectionStatus({ loading: false, message: null, error: false });
        setSourceModalOpen(true);
    };

    const handleTestConnection = async () => {
        setTestConnectionStatus({ loading: true, message: null, error: false });
        try {
            const form = document.getElementById('sourceForm') as HTMLFormElement;
            if (!form) return;
            const formato = (form.elements.namedItem('formato') as HTMLSelectElement)?.value;
            const url = (form.elements.namedItem('url') as HTMLInputElement)?.value;

            if (!url) {
                setTestConnectionStatus({ loading: false, message: "URL/Ruta requerida", error: true });
                return;
            }

            const res = await fetch(`${process.env.NEXT_PUBLIC_API_URL}/api/v1/conciliation/sources/test`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ formato, url })
            });
            const data = await res.json();
            if (res.ok) {
                setTestConnectionStatus({ loading: false, message: data.message || "Conexión exitosa", error: false });
            } else {
                setTestConnectionStatus({ loading: false, message: data.detail || "Error de conexión", error: true });
            }
        } catch (error) {
            setTestConnectionStatus({ loading: false, message: "Error al contactar el servidor backend", error: true });
        }
    };

    const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
        const file = e.target.files?.[0];
        if (!file) return;

        setUploadingFile(true);
        const formData = new FormData();
        formData.append("file", file);

        try {
            const res = await fetch(`${process.env.NEXT_PUBLIC_API_URL}/api/v1/conciliation/sources/upload`, {
                method: 'POST',
                body: formData
            });
            const data = await res.json();
            if (res.ok && data.path) {
                const urlInput = document.getElementsByName('url')[0] as HTMLInputElement;
                if (urlInput) urlInput.value = data.path;
                alert("Archivo subido y ruta lista para guardar.");
            } else {
                alert("Error subiendo el archivo: " + data.message);
            }
        } catch (err) {
            console.error("Upload error", err);
            alert("Error de red intentando subir archivo.");
        } finally {
            setUploadingFile(false);
        }
    };

    const handleSaveSource = async (e: React.FormEvent) => {
        e.preventDefault();
        const formData = new FormData(e.target as HTMLFormElement);
        const newSource = {
            nombre: formData.get('nombre'),
            formato: formData.get('formato'),
            ruta_o_url: formData.get('url'),
            estado: 'Activo'
        };

        try {
            const url = editingSource
                ? `${process.env.NEXT_PUBLIC_API_URL}/api/v1/conciliation/sources/${editingSource.id}`
                : `${process.env.NEXT_PUBLIC_API_URL}/api/v1/conciliation/sources`;
            const method = editingSource ? 'PUT' : 'POST';

            const res = await fetch(url, {
                method: method,
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(newSource)
            });
            if (res.ok) {
                setSourceModalOpen(false);
                fetchData();
            } else {
                alert("Error al guardar el origen de datos.");
            }
        } catch (error) {
            console.error(error);
            alert("Error de conexión al guardar.");
        }
    };

    const openRuleModal = (rule: any = null) => {
        setEditingRule(rule);
        setRuleModalOpen(true);
    };

    const handleSaveRule = async (e: React.FormEvent) => {
        e.preventDefault();
        const formData = new FormData(e.target as HTMLFormElement);
        const newRule = {
            nombre: formData.get('nombre'),
            estado: 'Activa',
            fuente_a: formData.get('fuente_a'),
            fuente_b: formData.get('fuente_b'),
            llaves_a: formData.get('llaves_a'),
            llaves_b: formData.get('llaves_b'),
            tolerancia: parseFloat(formData.get('tolerancia') as string),
            cron_schedule: formData.get('cron_schedule'),
            dias_atras_inicio: parseInt(formData.get('dias_atras_inicio') as string || '0', 10),
            hora_inicio: formData.get('hora_inicio') || '00:00',
            dias_atras_fin: parseInt(formData.get('dias_atras_fin') as string || '0', 10),
            hora_fin: formData.get('hora_fin') || '23:59'
        };

        try {
            const url = editingRule
                ? `${process.env.NEXT_PUBLIC_API_URL}/api/v1/conciliation/rules/${editingRule.id}`
                : `${process.env.NEXT_PUBLIC_API_URL}/api/v1/conciliation/rules`;
            const method = editingRule ? 'PUT' : 'POST';

            const res = await fetch(url, {
                method: method,
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(newRule)
            });
            if (res.ok) {
                setRuleModalOpen(false);
                fetchData();
            } else {
                alert("Error al guardar la regla de mapeo.");
            }
        } catch (error) {
            console.error(error);
            alert("Error de conexión al guardar la regla.");
        }
    };

    const handleExecuteRule = async (ruleId: number) => {
        try {
            const res = await fetch(`${process.env.NEXT_PUBLIC_API_URL}/api/v1/conciliation/execute/${ruleId}`, {
                method: 'POST'
            });
            if (res.ok) {
                const data = await res.json();
                if (data.summary?.total_registros_a === 0 && data.summary?.total_registros_b === 0) {
                    alert(`⚠️ Para el lapso seleccionado no hay registros en las fuentes A o B.\n\nEjecución finalizada sin datos que cruzar.`);
                } else {
                    alert(`Ejecución exitosa: ${data.message}.\nRegistros A: ${data.summary?.total_registros_a || 0} | Registros B: ${data.summary?.total_registros_b || 0}\nDiferencias: ${data.summary?.total_diferencias || 0}`);
                }
            } else {
                const errorData = await res.json();
                alert(`Error al ejecutar: ${errorData.detail || 'Fallo desconocido'}`);
            }
        } catch (error) {
            console.error(error);
            alert("Error de conexión al intentar ejecutar la regla.");
        }
    };

    return (
        <div className="max-w-[85rem] px-4 py-10 sm:px-6 lg:px-8 lg:py-14 mx-auto font-sans">
            {/* Header Section */}
            <header className="mb-8">
                <h1 className="text-2xl font-bold text-gray-900 dark:text-white">Configuración de Conciliaciones</h1>
                <p className="text-sm text-gray-500 dark:text-gray-400 mt-1">Gestiona las conexiones a orígenes de datos y reglas de mapeo.</p>
            </header>

            <div className="grid lg:grid-cols-3 gap-8">
                {/* Left Column: Connections */}
                <div className="lg:col-span-1">
                    <div className="bg-white border border-gray-200 shadow-sm rounded-xl dark:bg-neutral-800 dark:border-neutral-700">
                        <div className="p-5">
                            <h3 className="text-lg font-bold text-gray-800 dark:text-white mb-4">Orígenes de Datos</h3>

                            <div className="space-y-4">
                                {sources.map((src) => (
                                    <div key={src.id} className="flex items-center gap-x-4 p-3 hover:bg-gray-50 dark:hover:bg-neutral-800/50 rounded-lg transition-colors border border-transparent hover:border-gray-200 dark:hover:border-neutral-700">
                                        <div className={`flex-shrink-0 size-10 bg-${src.color || 'blue'}-50 text-${src.color || 'blue'}-600 rounded-lg flex justify-center items-center dark:bg-${src.color || 'blue'}-900/30 dark:text-${src.color || 'blue'}-500`}>
                                            <svg className="size-5" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" /><polyline points="7 10 12 15 17 10" /><line x1="12" x2="12" y1="15" y2="3" /></svg>
                                        </div>
                                        <div className="grow">
                                            <h4 className="text-sm font-semibold text-gray-800 dark:text-white">{src.nombre}</h4>
                                            <p className="text-xs text-green-600 dark:text-green-500 font-medium">{src.estado} - {src.formato}</p>
                                        </div>
                                        <div>
                                            <button onClick={() => openSourceModal(src)} type="button" className="text-sm font-medium text-blue-600 hover:text-blue-700 dark:text-blue-500">Editar</button>
                                        </div>
                                    </div>
                                ))}
                            </div>

                            <div className="mt-6">
                                <button onClick={() => openSourceModal()} type="button" className="w-full py-2.5 px-3 inline-flex justify-center items-center gap-x-2 text-sm font-medium rounded-lg border border-dashed border-gray-300 bg-white text-gray-700 shadow-sm hover:bg-gray-50 focus:outline-none focus:bg-gray-50 disabled:opacity-50 disabled:pointer-events-none dark:bg-neutral-800 dark:border-neutral-700 dark:text-white dark:hover:bg-neutral-700">
                                    <svg className="size-4" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M5 12h14" /><path d="M12 5v14" /></svg>
                                    Nuevo Origen
                                </button>
                            </div>
                        </div>
                    </div>
                </div>

                {/* Right Column: Mapping Rules */}
                <div className="lg:col-span-2">
                    <div className="bg-white border border-gray-200 shadow-sm rounded-xl dark:bg-neutral-800 dark:border-neutral-700">
                        <div className="p-5">
                            <div className="flex justify-between items-center mb-6">
                                <h3 className="text-lg font-bold text-gray-800 dark:text-white">Reglas de Mapeo y Cruce</h3>
                                <button onClick={() => openRuleModal()} type="button" className="py-2 px-4 inline-flex items-center gap-x-2 text-sm font-medium rounded-lg border border-transparent bg-blue-600 text-white hover:bg-blue-700 shadow-sm disabled:opacity-50">
                                    <svg className="size-4" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M5 12h14" /><path d="M12 5v14" /></svg>
                                    Nueva Regla
                                </button>
                            </div>

                            {/* Rule Cards */}
                            {rules.map((rule) => (
                                <div key={rule.id} className="border border-gray-200 rounded-xl p-5 dark:border-neutral-700 hover:shadow-md transition-shadow mb-4">
                                    <div className="flex justify-between items-start mb-4">
                                        <div>
                                            <h4 className="font-bold text-gray-900 dark:text-white text-base">{rule.nombre}</h4>
                                            <p className="text-sm text-gray-500 dark:text-gray-400 mt-1">Regla de conciliación programada.</p>
                                        </div>
                                        <span className="py-1 px-2.5 inline-flex items-center gap-1 text-xs font-semibold bg-green-100 text-green-800 rounded-full dark:bg-green-900/30 dark:text-green-500">
                                            <span className="w-1.5 h-1.5 rounded-full bg-green-500"></span>
                                            {rule.estado}
                                        </span>
                                    </div>

                                    <div className="grid grid-cols-2 gap-4 text-sm mb-5">
                                        <div>
                                            <p className="text-gray-500 mb-2 font-medium">Fuente A ({rule.fuente_a})</p>
                                            <div className="bg-gray-50 p-3 rounded-lg border border-gray-200 dark:bg-neutral-900/50 dark:border-neutral-700">
                                                <code className="text-xs font-mono text-purple-600 dark:text-purple-400 font-semibold px-1 py-0.5 bg-purple-50 dark:bg-purple-900/20 rounded">{rule.llaves_a?.split(',')[0]?.trim()}</code> = Identificador<br />
                                                <div className="mt-1"></div>
                                                <code className="text-xs font-mono text-blue-600 dark:text-blue-400 font-semibold px-1 py-0.5 bg-blue-50 dark:bg-blue-900/20 rounded">{rule.llaves_a?.split(',')[1]?.trim() || 'N/A'}</code> = Valor
                                            </div>
                                        </div>
                                        <div>
                                            <p className="text-gray-500 mb-2 font-medium">Fuente B ({rule.fuente_b})</p>
                                            <div className="bg-gray-50 p-3 rounded-lg border border-gray-200 dark:bg-neutral-900/50 dark:border-neutral-700">
                                                <code className="text-xs font-mono text-purple-600 dark:text-purple-400 font-semibold px-1 py-0.5 bg-purple-50 dark:bg-purple-900/20 rounded">{rule.llaves_b?.split(',')[0]?.trim()}</code> = Identificador<br />
                                                <div className="mt-1"></div>
                                                <code className="text-xs font-mono text-blue-600 dark:text-blue-400 font-semibold px-1 py-0.5 bg-blue-50 dark:bg-blue-900/20 rounded">{rule.llaves_b?.split(',')[1]?.trim() || 'N/A'}</code> = Valor
                                            </div>
                                        </div>
                                    </div>

                                    <div className="flex items-center justify-between text-sm pt-4 border-t border-gray-100 dark:border-neutral-700">
                                        <div className="flex gap-4">
                                            <div className="text-gray-500">
                                                Tolerancia: <span className="font-semibold text-gray-800 dark:text-white">{rule.tolerancia}</span>
                                            </div>
                                            <div className="text-gray-500">
                                                Cron: <span className="font-semibold text-gray-800 dark:text-white">{rule.cron_schedule}</span>
                                            </div>
                                        </div>
                                        <div className="flex items-center gap-x-3">
                                            <button onClick={() => handleExecuteRule(rule.id)} type="button" className="text-green-600 hover:text-green-700 dark:text-green-500 font-medium inline-flex items-center gap-x-1">
                                                <svg className="size-4" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><polygon points="5 3 19 12 5 21 5 3" /></svg>
                                                Ejecutar
                                            </button>
                                            <button onClick={() => openRuleModal(rule)} type="button" className="text-blue-600 hover:text-blue-700 dark:text-blue-500 font-medium">Editar</button>
                                        </div>
                                    </div>
                                </div>
                            ))}
                            {/* End Rule Card */}

                        </div>
                    </div>
                </div>
            </div>

            {/* Source Modal Overlay */}
            {isSourceModalOpen && (
                <div className="fixed inset-0 z-50 flex items-center justify-center bg-gray-900 bg-opacity-50 overflow-y-auto px-4 py-6 sm:px-0">
                    <div className="bg-white rounded-xl shadow-lg w-full max-w-lg dark:bg-neutral-800 dark:border dark:border-neutral-700 animate-in fade-in zoom-in-95 duration-200">
                        <div className="flex justify-between items-center py-3 px-4 border-b dark:border-neutral-700">
                            <h3 className="font-bold text-gray-800 dark:text-white">
                                {editingSource ? 'Editar Origen de Datos' : 'Nuevo Origen de Datos'}
                            </h3>
                            <button onClick={() => setSourceModalOpen(false)} className="size-8 inline-flex justify-center items-center gap-x-2 rounded-full border border-transparent bg-gray-100 text-gray-800 hover:bg-gray-200 dark:bg-neutral-700 dark:hover:bg-neutral-600 dark:text-neutral-400">
                                <span className="sr-only">Close</span>
                                <svg className="flex-shrink-0 size-4" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M18 6 6 18" /><path d="m6 6 12 12" /></svg>
                            </button>
                        </div>
                        <div className="p-4 overflow-y-auto">
                            <form id="sourceForm" key={editingSource ? editingSource.id : 'new'} onSubmit={handleSaveSource}>
                                <div className="space-y-4">
                                    <div>
                                        <label className="block text-sm font-medium mb-2 dark:text-white">Nombre del Sistema</label>
                                        <input name="nombre" type="text" className="py-2.5 px-3 block w-full border-gray-200 rounded-lg text-sm focus:border-blue-500 focus:ring-blue-500 disabled:opacity-50 disabled:pointer-events-none dark:bg-neutral-900 dark:border-neutral-700 dark:text-neutral-400 dark:placeholder-neutral-500 dark:focus:ring-neutral-600 border" defaultValue={editingSource?.nombre || ''} required placeholder="Ej. Core Bancario" />
                                    </div>
                                    <div>
                                        <label className="block text-sm font-medium mb-2 dark:text-white">Tipo de Origen</label>
                                        <select name="formato" aria-label="Tipo de Origen" className="py-2.5 px-3 block w-full border-gray-200 rounded-lg text-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-neutral-900 dark:border-neutral-700 dark:text-neutral-400 border" defaultValue={editingSource?.formato || 'API REST'}>
                                            <option>API REST</option>
                                            <option>Base de Datos (PostgreSQL)</option>
                                            <option>Archivo CSV/SFTP</option>
                                        </select>
                                    </div>
                                    <div>
                                        <label className="block text-sm font-medium mb-2 dark:text-white">URL / URI de Conexión (o Ruta Local)</label>
                                        <input name="url" type="text" className="py-2.5 px-3 block w-full border-gray-200 rounded-lg text-sm focus:border-blue-500 focus:ring-blue-500 disabled:opacity-50 disabled:pointer-events-none dark:bg-neutral-900 dark:border-neutral-700 dark:text-neutral-400 border" defaultValue={editingSource?.ruta_o_url || ''} required placeholder="https://api.empresa.com/v1/export o sftp://..." />
                                    </div>
                                    <div className="pt-2">
                                        <label className="block text-sm font-medium mb-2 text-gray-500 italic dark:text-gray-400">¿Tienes un archivo estático? Súbelo aquí para obtener la ruta:</label>
                                        <input type="file" title="Seleccionar archivo transaccional" disabled={uploadingFile} onChange={handleFileUpload} accept=".csv, .xlsx, .xls" className="block w-full border border-gray-200 shadow-sm rounded-lg text-sm focus:z-10 focus:border-blue-500 focus:ring-blue-500 disabled:opacity-50 disabled:pointer-events-none dark:bg-neutral-900 dark:border-neutral-700 dark:text-neutral-400 file:bg-gray-50 file:border-0 file:me-4 file:py-2.5 file:px-4 dark:file:bg-neutral-700 dark:file:text-neutral-400" />
                                        {uploadingFile && <p className="text-xs text-blue-500 mt-2">Subiendo archivo al servidor, por favor espera...</p>}
                                    </div>
                                </div>
                                {testConnectionStatus.message && (
                                    <div className={`mt-4 p-3 rounded-lg text-sm flex items-center gap-2 ${testConnectionStatus.error ? 'bg-red-50 text-red-600 dark:bg-red-900/30 dark:text-red-500' : 'bg-green-50 text-green-600 dark:bg-green-900/30 dark:text-green-500'}`}>
                                        {testConnectionStatus.error ? (
                                            <svg className="size-4 flex-shrink-0" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><circle cx="12" cy="12" r="10" /><line x1="12" y1="8" x2="12" y2="12" /><line x1="12" y1="16" x2="12.01" y2="16" /></svg>
                                        ) : (
                                            <svg className="size-4 flex-shrink-0" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14" /><polyline points="22 4 12 14.01 9 11.01" /></svg>
                                        )}
                                        {testConnectionStatus.message}
                                    </div>
                                )}
                                <div className="mt-6 flex justify-between gap-x-2">
                                    <button type="button" onClick={handleTestConnection} disabled={testConnectionStatus.loading} className="py-2 px-3 inline-flex items-center gap-x-2 text-sm font-medium rounded-lg border border-gray-200 bg-white text-gray-800 shadow-sm hover:bg-gray-50 disabled:opacity-50 dark:bg-neutral-900 dark:border-neutral-700 dark:text-white dark:hover:bg-neutral-800">
                                        {testConnectionStatus.loading ? (
                                            <svg className="animate-spin size-4" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M21 12a9 9 0 1 1-6.219-8.56" /></svg>
                                        ) : (
                                            <svg className="size-4" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M5 12h14" /><path d="m12 5 7 7-7 7" /></svg>
                                        )}
                                        {testConnectionStatus.loading ? 'Probando...' : 'Probar Conexión'}
                                    </button>
                                    <div className="flex gap-x-2">
                                        <button type="button" onClick={() => setSourceModalOpen(false)} className="py-2 px-3 inline-flex items-center gap-x-2 text-sm font-medium rounded-lg border border-gray-200 bg-white text-gray-800 shadow-sm hover:bg-gray-50 disabled:opacity-50 dark:bg-neutral-900 dark:border-neutral-700 dark:text-white dark:hover:bg-neutral-800">
                                            Cancelar
                                        </button>
                                        <button type="submit" className="py-2 px-3 inline-flex items-center gap-x-2 text-sm font-semibold rounded-lg border border-transparent bg-blue-600 text-white hover:bg-blue-700 disabled:opacity-50">
                                            Guardar Origen
                                        </button>
                                    </div>
                                </div>
                            </form>
                        </div>
                    </div>
                </div>
            )}

            {/* Rule Modal Overlay */}
            {isRuleModalOpen && (
                <div className="fixed inset-0 z-50 flex items-center justify-center bg-gray-900 bg-opacity-50 overflow-y-auto px-4 py-6 sm:px-0">
                    <div className="bg-white rounded-xl shadow-lg w-full max-w-2xl dark:bg-neutral-800 dark:border dark:border-neutral-700 animate-in fade-in zoom-in-95 duration-200">
                        <div className="flex justify-between items-center py-3 px-4 border-b dark:border-neutral-700">
                            <h3 className="font-bold text-gray-800 dark:text-white">
                                {editingRule ? 'Editar Regla de Mapeo' : 'Nueva Regla de Mapeo'}
                            </h3>
                            <button onClick={() => setRuleModalOpen(false)} className="size-8 inline-flex justify-center items-center gap-x-2 rounded-full border border-transparent bg-gray-100 text-gray-800 hover:bg-gray-200 dark:bg-neutral-700 dark:hover:bg-neutral-600 dark:text-neutral-400">
                                <span className="sr-only">Close</span>
                                <svg className="flex-shrink-0 size-4" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M18 6 6 18" /><path d="m6 6 12 12" /></svg>
                            </button>
                        </div>
                        <div className="p-4 overflow-y-auto max-h-[80vh]">
                            <form key={editingRule ? editingRule.id : 'new'} onSubmit={handleSaveRule}>
                                <div className="space-y-4">
                                    <div>
                                        <label className="block text-sm font-medium mb-2 dark:text-white">Nombre de la Regla</label>
                                        <input name="nombre" type="text" className="py-2.5 px-3 block w-full border-gray-200 rounded-lg text-sm focus:border-blue-500 focus:ring-blue-500 disabled:opacity-50 disabled:pointer-events-none dark:bg-neutral-900 dark:border-neutral-700 dark:text-neutral-400 border" defaultValue={editingRule?.nombre || ''} required placeholder="Ej. Cruce Diario" />
                                    </div>
                                    <div className="grid grid-cols-2 gap-4">
                                        <div>
                                            <label className="block text-sm font-medium mb-2 dark:text-white">Fuente Principal (A)</label>
                                            <select name="fuente_a" aria-label="Fuente Principal (A)" className="py-2.5 px-3 block w-full border-gray-200 rounded-lg text-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-neutral-900 dark:border-neutral-700 dark:text-neutral-400 border" defaultValue={editingRule?.fuente_a || ''}>
                                                <option value="" disabled>Selecciona un Origen</option>
                                                {sources.map(src => (
                                                    <option key={`a-${src.id}`} value={src.nombre}>{src.nombre}</option>
                                                ))}
                                            </select>
                                        </div>
                                        <div>
                                            <label className="block text-sm font-medium mb-2 dark:text-white">Fuente a Comparar (B)</label>
                                            <select name="fuente_b" aria-label="Fuente a Comparar (B)" className="py-2.5 px-3 block w-full border-gray-200 rounded-lg text-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-neutral-900 dark:border-neutral-700 dark:text-neutral-400 border" defaultValue={editingRule?.fuente_b || ''}>
                                                <option value="" disabled>Selecciona un Origen</option>
                                                {sources.map(src => (
                                                    <option key={`b-${src.id}`} value={src.nombre}>{src.nombre}</option>
                                                ))}
                                            </select>
                                        </div>
                                    </div>
                                    <div className="grid grid-cols-2 gap-4">
                                        <div>
                                            <label className="block text-sm font-medium mb-2 dark:text-white">Campos Llave (A)</label>
                                            <input name="llaves_a" type="text" className="py-2.5 px-3 block w-full border-gray-200 rounded-lg text-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-neutral-900 dark:border-neutral-700 dark:text-neutral-400 border" defaultValue={editingRule?.llaves_a || ''} placeholder="tx_id, monto" />
                                            <p className="text-xs text-gray-500 mt-1">Separados por coma</p>
                                        </div>
                                        <div>
                                            <label className="block text-sm font-medium mb-2 dark:text-white">Campos Llave (B)</label>
                                            <input name="llaves_b" type="text" className="py-2.5 px-3 block w-full border-gray-200 rounded-lg text-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-neutral-900 dark:border-neutral-700 dark:text-neutral-400 border" defaultValue={editingRule?.llaves_b || ''} placeholder="tx_referencia_id, valor" />
                                        </div>
                                    </div>

                                    <div className="grid grid-cols-4 gap-4 pb-2 border-b border-gray-100 dark:border-neutral-700">
                                        <div className="col-span-4">
                                            <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider">Parámetros de Tiempo (Automático)</p>
                                        </div>
                                        <div>
                                            <label htmlFor="dias_atras_inicio" className="block text-xs font-medium mb-1 dark:text-white text-gray-700">Días atrás (Desde)</label>
                                            <input id="dias_atras_inicio" name="dias_atras_inicio" type="number" min="0" className="py-2 px-3 block w-full border-gray-200 rounded-lg text-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-neutral-900 dark:border-neutral-700 dark:text-neutral-400 border" defaultValue={editingRule?.dias_atras_inicio ?? 0} placeholder="Ej. 1" title="Días atrás para el inicio del rango" />
                                        </div>
                                        <div>
                                            <label htmlFor="hora_inicio" className="block text-xs font-medium mb-1 dark:text-white text-gray-700">Hora Exclusiva</label>
                                            <input id="hora_inicio" name="hora_inicio" type="time" className="py-2 px-3 block w-full border-gray-200 rounded-lg text-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-neutral-900 dark:border-neutral-700 dark:text-neutral-400 border" defaultValue={editingRule?.hora_inicio || '00:00'} title="Hora de inicio del rango" />
                                        </div>
                                        <div>
                                            <label htmlFor="dias_atras_fin" className="block text-xs font-medium mb-1 dark:text-white text-gray-700">Días atrás (Hasta)</label>
                                            <input id="dias_atras_fin" name="dias_atras_fin" type="number" min="0" className="py-2 px-3 block w-full border-gray-200 rounded-lg text-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-neutral-900 dark:border-neutral-700 dark:text-neutral-400 border" defaultValue={editingRule?.dias_atras_fin ?? 0} placeholder="Ej. 0" title="Días atrás para el fin del rango" />
                                        </div>
                                        <div>
                                            <label htmlFor="hora_fin" className="block text-xs font-medium mb-1 dark:text-white text-gray-700">Hora Exclusiva</label>
                                            <input id="hora_fin" name="hora_fin" type="time" className="py-2 px-3 block w-full border-gray-200 rounded-lg text-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-neutral-900 dark:border-neutral-700 dark:text-neutral-400 border" defaultValue={editingRule?.hora_fin || '23:59'} title="Hora de fin del rango" />
                                        </div>
                                    </div>
                                    <div className="grid grid-cols-2 gap-4">
                                        <div>
                                            <label className="block text-sm font-medium mb-2 dark:text-white">Tolerancia en Monto</label>
                                            <input name="tolerancia" type="number" step="0.01" aria-label="Tolerancia en Monto" placeholder="0.00" className="py-2.5 px-3 block w-full border-gray-200 rounded-lg text-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-neutral-900 dark:border-neutral-700 dark:text-neutral-400 border" defaultValue={editingRule?.tolerancia || '0.00'} />
                                        </div>
                                        <div>
                                            <label className="block text-sm font-medium mb-2 dark:text-white">Cron Schedule</label>
                                            <input name="cron_schedule" type="text" className="py-2.5 px-3 block w-full border-gray-200 rounded-lg text-sm focus:border-blue-500 focus:ring-blue-500 dark:bg-neutral-900 dark:border-neutral-700 dark:text-neutral-400 border" defaultValue={editingRule?.cron_schedule || '0 23 * * *'} placeholder="0 23 * * *" />
                                        </div>
                                    </div>
                                </div>
                                <div className="mt-6 flex justify-end gap-x-2">
                                    <button type="button" onClick={() => setRuleModalOpen(false)} className="py-2 px-3 inline-flex items-center gap-x-2 text-sm font-medium rounded-lg border border-gray-200 bg-white text-gray-800 shadow-sm hover:bg-gray-50 disabled:opacity-50 disabled:pointer-events-none dark:bg-neutral-900 dark:border-neutral-700 dark:text-white dark:hover:bg-neutral-800">
                                        Cancelar
                                    </button>
                                    <button type="submit" className="py-2 px-3 inline-flex items-center gap-x-2 text-sm font-semibold rounded-lg border border-transparent bg-blue-600 text-white hover:bg-blue-700 disabled:opacity-50 disabled:pointer-events-none">
                                        Guardar Regla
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
