"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense, useState, type ReactNode } from "react";

import { ErrorBanner, LoadingBlock, cn } from "@/components/ui";
import { AuthProvider, useAuth } from "@/features/auth/auth-provider";

const NAV = [
  { href: "/", label: "Dashboard" },
  { href: "/research/new", label: "New research" },
  { href: "/research", label: "Research projects" },
  { href: "/prospects", label: "Prospects" },
];

function isActive(pathname: string, href: string): boolean {
  if (href === "/") return pathname === "/";
  if (href === "/research") return pathname === "/research" || /^\/research\/\d+/.test(pathname);
  return pathname === href || pathname.startsWith(`${href}/`);
}

function NavLinks({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  return (
    <>
      {NAV.map((item) => (
        <Link
          key={item.href}
          href={item.href}
          onClick={onNavigate}
          className={cn(
            "rounded-lg px-3 py-2 text-sm font-medium transition-colors",
            isActive(pathname, item.href) ? "bg-accent-soft text-accent-strong" : "text-muted hover:bg-surface-muted hover:text-foreground",
          )}
        >
          {item.label}
        </Link>
      ))}
    </>
  );
}

function StaticNavLinks() {
  return (
    <>
      {NAV.map((item) => (
        <Link key={item.href} href={item.href} className="rounded-lg px-3 py-2 text-sm font-medium text-muted">
          {item.label}
        </Link>
      ))}
    </>
  );
}

function Logo() {
  return (
    <Link href="/" className="flex items-center gap-2 font-semibold tracking-tight">
      <span className="grid h-7 w-7 place-items-center rounded-lg bg-accent text-xs font-bold text-white dark:text-[#06181a]">DR</span>
      DentalReach AI
    </Link>
  );
}

function ShellInner({ children }: { children: ReactNode }) {
  const { user, loading, error, logout } = useAuth();
  const [open, setOpen] = useState(false);

  if (loading) {
    return (
      <div className="mx-auto max-w-6xl px-4">
        <LoadingBlock label="Checking your session…" />
      </div>
    );
  }
  if (!user) {
    return (
      <div className="mx-auto max-w-xl px-4 py-10">
        <ErrorBanner message={error ?? "You are signed out."} />
      </div>
    );
  }

  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <aside className="border-b border-border bg-surface md:sticky md:top-0 md:h-screen md:w-60 md:shrink-0 md:border-b-0 md:border-r">
        <div className="flex items-center justify-between px-4 py-4 md:px-5">
          <Logo />
          <button
            type="button"
            className="rounded-lg border border-border px-2.5 py-1.5 text-sm md:hidden"
            aria-expanded={open}
            aria-controls="main-nav"
            onClick={() => setOpen((v) => !v)}
          >
            Menu
          </button>
        </div>
        <nav id="main-nav" className={cn("flex-col gap-1 px-3 pb-4 md:flex", open ? "flex" : "hidden")}>
          <Suspense fallback={<StaticNavLinks />}>
            <NavLinks onNavigate={() => setOpen(false)} />
          </Suspense>
          <div className="mt-4 border-t border-border pt-4 md:mt-8">
            <p className="truncate px-3 text-xs text-muted" title={user.email}>
              {user.email}
            </p>
            <button type="button" onClick={logout} className="mt-2 rounded-lg px-3 py-2 text-left text-sm text-muted hover:bg-surface-muted hover:text-foreground">
              Sign out
            </button>
          </div>
        </nav>
      </aside>
      <main className="min-w-0 flex-1 px-4 py-6 sm:px-6 lg:px-10 lg:py-8">
        <div className="mx-auto max-w-6xl">{children}</div>
      </main>
    </div>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <AuthProvider>
      <ShellInner>{children}</ShellInner>
    </AuthProvider>
  );
}
