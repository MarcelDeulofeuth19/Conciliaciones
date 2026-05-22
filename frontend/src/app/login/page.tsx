"use client";

import { useState, FormEvent, useEffect, Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useAuth } from "@/contexts/AuthContext";
import { IconEye, IconShield } from "@/components/Icons";

type Phrase = { w1: string; em1: string; w2: string; em2: string };

const PHRASES: Phrase[] = [
  { w1: "peso",         em1: "cuadrado",   w2: "cruce",      em2: "auditado"   },
  { w1: "CUS",          em1: "trazado",    w2: "partida",    em2: "conciliada" },
  { w1: "movimiento",   em1: "comprobado", w2: "saldo",      em2: "en cero"    },
  { w1: "archivo",      em1: "cruzado",    w2: "diferencia", em2: "resuelta"   },
  { w1: "corresponsal", em1: "alineado",   w2: "centavo",    em2: "ubicado"    },
  { w1: "cierre",       em1: "a tiempo",   w2: "cifra",      em2: "defendible" },
];

const PHRASE_DURATION_MS = 8000;
const FADE_OUT_MS = 500;

function Brandmark() {
  return (
    <div className="alo-brandmark">
      <div className="alo-logo">
        <img src="/alocredit-logo.webp" alt="Alocredit" width={50} height={50} />
      </div>
      <div className="alo-brandtext">
        <span className="alo-brandtag-strong">Central de Conciliaciones</span>
        <span className="alo-brandtag">Sistema interno</span>
      </div>
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense
      fallback={
        <div className="alo-login">
          <div className="alo-shell">
            <div className="alo-right">
              <span className="spinner" style={{ color: "#1c39b0" }} />
            </div>
          </div>
        </div>
      }
    >
      <LoginInner />
    </Suspense>
  );
}

function LoginInner() {
  const { login, user, loading } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const next = params.get("next") || "/";

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showPwd, setShowPwd] = useState(false);

  const [phraseIdx, setPhraseIdx] = useState(0);
  const [headlineOut, setHeadlineOut] = useState(false);

  useEffect(() => {
    if (!loading && user) router.replace(next);
  }, [user, loading, next, router]);

  useEffect(() => {
    setPhraseIdx(Math.floor(Math.random() * PHRASES.length));

    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduced) return;

    let swapT: number | null = null;
    const cycle = window.setInterval(() => {
      setHeadlineOut(true);
      swapT = window.setTimeout(() => {
        setPhraseIdx((i) => (i + 1) % PHRASES.length);
        setHeadlineOut(false);
      }, FADE_OUT_MS);
    }, PHRASE_DURATION_MS);

    return () => {
      if (swapT) window.clearTimeout(swapT);
      window.clearInterval(cycle);
    };
  }, []);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await login(email, password);
      router.replace(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error al iniciar sesión");
    } finally {
      setSubmitting(false);
    }
  };

  const today = new Date().toLocaleDateString("es-CO", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
  const phrase = PHRASES[phraseIdx];

  return (
    <div className="alo-login">
      <div className="alo-shell">
        {/* ───── LEFT · panel navy institucional ───── */}
        <aside className="alo-left">
          <div className="alo-left-inner">
            <div className="alo-left-top">
              <Brandmark />

              <div className="alo-hero">
                <div className="alo-eyebrow">
                  Sistema interno · Personal autorizado
                </div>

                <h1
                  className={`alo-headline ${headlineOut ? "is-out" : ""}`}
                  aria-live="polite"
                >
                  Cada {phrase.w1}<br />
                  <em>{phrase.em1}</em>,<br />
                  cada {phrase.w2}<br />
                  <em>{phrase.em2}.</em>
                </h1>

                <p className="alo-sub">
                  La capa de precisión contable que orquesta cada movimiento entre tus bases
                  internas y los corresponsales del país — PSE, Efecty, Bancolombia y más.
                </p>

                <div className="alo-ledger" role="note" aria-label="Vista previa del motor">
                  <div className="alo-ledger-head">
                    <span className="alo-pulse" />
                    <span>Motor activo · {today}</span>
                  </div>
                  <ul className="alo-ledger-rows">
                    <li>
                      <span className="ref">CUS · 7841220</span>
                      <span className="amt">$ 1.250.000</span>
                      <span className="ok">✓</span>
                    </li>
                    <li>
                      <span className="ref">CC · 1014·CUS</span>
                      <span className="amt">$&nbsp;&nbsp;&nbsp;320.500</span>
                      <span className="ok">✓</span>
                    </li>
                    <li>
                      <span className="ref">PSE · BTA09</span>
                      <span className="amt">$&nbsp;&nbsp;&nbsp;485.900</span>
                      <span className="ok">✓</span>
                    </li>
                    <li>
                      <span className="ref">Val+Fecha · fallback</span>
                      <span className="amt">$&nbsp;&nbsp;&nbsp;&nbsp;72.300</span>
                      <span className="ok">✓</span>
                    </li>
                  </ul>
                </div>
              </div>
            </div>

            <div className="alo-footer">
              <span>v2.0 · Bogotá</span>
              <span>
                <span className="dot" />
                SOC 2 · TLS 1.3 · Audit trail
              </span>
            </div>
          </div>
        </aside>

        {/* ───── RIGHT · panel blanco institucional ───── */}
        <section className="alo-right">
          <div className="alo-card">
            <div className="alo-mobile-brand">
              <Brandmark />
            </div>

            <div className="alo-welcome">
              <h2>
                Bienvenido <em>de vuelta.</em>
              </h2>
              <p>Inicia sesión con tu cuenta corporativa para continuar.</p>
            </div>

            <form className="alo-form" onSubmit={handleSubmit}>
              <div className="alo-field">
                <label htmlFor="alo-email">Correo corporativo</label>
                <input
                  id="alo-email"
                  type="email"
                  required
                  autoFocus
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="alo-input"
                  placeholder="usuario@alocredit.co"
                  autoComplete="email"
                />
              </div>

              <div className="alo-field">
                <label htmlFor="alo-pwd">Contraseña</label>
                <input
                  id="alo-pwd"
                  type={showPwd ? "text" : "password"}
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="alo-input pwd"
                  placeholder="••••••••••"
                  autoComplete="current-password"
                />
                <button
                  type="button"
                  onClick={() => setShowPwd((v) => !v)}
                  className="alo-eye"
                  aria-label={showPwd ? "Ocultar contraseña" : "Mostrar contraseña"}
                >
                  <IconEye size={17} />
                </button>
              </div>

              {error && (
                <div className="alo-error" role="alert">
                  <svg
                    width="16" height="16" viewBox="0 0 24 24"
                    fill="none" stroke="currentColor" strokeWidth="2"
                    style={{ marginTop: 1, flexShrink: 0 }}
                  >
                    <circle cx="12" cy="12" r="10" />
                    <line x1="12" y1="8" x2="12" y2="12" />
                    <line x1="12" y1="16" x2="12.01" y2="16" />
                  </svg>
                  <span>{error}</span>
                </div>
              )}

              <button type="submit" disabled={submitting} className="alo-submit">
                {submitting ? (
                  <>
                    <span className="spinner" /> Iniciando…
                  </>
                ) : (
                  "Iniciar sesión"
                )}
              </button>
            </form>

            <div className="alo-trust">
              <IconShield size={12} />
              <span>Conexión cifrada · Audit trail</span>
            </div>

            <p className="alo-help">
              ¿Olvidaste tu contraseña?{" "}
              <a href="mailto:soporte@alocredit.co">Contactar al administrador</a>
            </p>
          </div>
        </section>
      </div>
    </div>
  );
}
