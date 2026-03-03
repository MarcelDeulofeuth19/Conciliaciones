import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import PrelineScript from "@/components/PrelineScript";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "Central de Conciliaciones",
  description: "Sistema orquestador de cruces de transacciones.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body
        className={`${geistSans.variable} ${geistMono.variable} antialiased min-h-screen bg-gray-50 flex flex-col`}
      >
        <header className="flex flex-wrap sm:justify-start sm:flex-nowrap w-full bg-white text-sm py-4 dark:bg-neutral-800">
          <nav className="max-w-[85rem] w-full mx-auto px-4 sm:flex sm:items-center sm:justify-between" aria-label="Global">
            <a className="flex-none flex items-center gap-2 text-xl font-semibold dark:text-white text-blue-800" href="/">
              <img src="/logo.png" alt="Logo Central de Conciliaciones" className="h-8 w-auto rounded" />
              Central de Conciliaciones
            </a>
            <div className="flex flex-row items-center gap-5 mt-5 sm:justify-end sm:mt-0 sm:ps-5">
              <a className="font-medium text-gray-600 hover:text-gray-400 dark:text-neutral-400 dark:hover:text-neutral-500" href="/">Dashboard</a>
              <a className="font-medium text-gray-600 hover:text-gray-400 dark:text-neutral-400 dark:hover:text-neutral-500" href="/config">Configuración</a>
            </div>
          </nav>
        </header>
        <main className="flex-grow max-w-7xl mx-auto w-full">
          {children}
        </main>
        <PrelineScript />
      </body>
    </html>
  );
}
