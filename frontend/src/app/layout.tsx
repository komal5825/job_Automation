import type { Metadata } from "next";
import Link from "next/link";
import NavAuth from "@/components/NavAuth";
import "./globals.css";

export const metadata: Metadata = {
  title: "ATS System",
  description: "AI-assisted job discovery and application tracking",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full flex flex-col bg-zinc-50 text-zinc-900">
        <header className="border-b bg-white">
          <nav className="mx-auto flex max-w-4xl items-center gap-6 px-6 py-3 text-sm">
            <Link href="/" className="font-semibold">ATS System</Link>
            <Link href="/dashboard">Dashboard</Link>
            <Link href="/resume">Resume</Link>
            <Link href="/profile">Profile</Link>
            <Link href="/jobs">Jobs</Link>
            <Link href="/applications">Applications</Link>
            <Link href="/settings">Settings</Link>
            <NavAuth />
          </nav>
        </header>
        <main className="mx-auto w-full max-w-4xl flex-1 px-6 py-8">{children}</main>
      </body>
    </html>
  );
}
