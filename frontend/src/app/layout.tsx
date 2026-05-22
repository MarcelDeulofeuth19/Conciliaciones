import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import PrelineScript from "@/components/PrelineScript";
import Sidebar from "@/components/Sidebar";
import Topbar from "@/components/Topbar";
import { AuthProvider } from "@/contexts/AuthContext";
import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Central de Conciliaciones — Alocredit",
  description: "Sistema orquestador de cruces de transacciones.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="es">
      <body className={`${geistSans.variable} ${geistMono.variable} antialiased`}>
        <AuthProvider>
          <div className="min-h-screen flex">
            <Sidebar />
            <div className="flex-1 flex flex-col min-w-0">
              <Topbar />
              <main className="flex-1">{children}</main>
            </div>
          </div>
        </AuthProvider>
        <PrelineScript />
      </body>
    </html>
  );
}
