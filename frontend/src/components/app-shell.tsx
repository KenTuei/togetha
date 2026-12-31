"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Bell,
  CalendarDays,
  CalendarHeart,
  Clock3,
  ChevronDown,
  CircleUserRound,
  ChevronLeft,
  ChevronRight,
  LogOut,
  Mail,
  Settings,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { useEffect, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { CloudShader } from "@/components/ui/cloud-shader";
import type { UnreadNotificationCount } from "@/lib/types";

const navigation = [
  { label: "Calendar", href: "/calendar", icon: CalendarDays },
  { label: "My Events", href: "/events", icon: CalendarHeart },
  { label: "Invitations", href: "/invitations", icon: Mail },
  { label: "Notifications", href: "/notifications", icon: Bell },
  { label: "Reminders", href: "/reminders", icon: Clock3 },
  { label: "Settings", href: "/settings", icon: Settings },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname() ?? "/";
  const { user, ready, signOut, request } = useAuth();
  const [signOutError, setSignOutError] = useState<string | null>(null);
  const [signingOut, setSigningOut] = useState(false);
  const [unreadCount, setUnreadCount] = useState(0);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  useEffect(() => {
    if (!user) {
      setUnreadCount(0);
      return;
    }

    let active = true;
    const loadUnreadCount = async () => {
      try {
        const result = await request<UnreadNotificationCount>(
          "/notifications/unread-count",
        );
        if (active) setUnreadCount(result.count);
      } catch {
        if (active) setUnreadCount(0);
      }
    };

    void loadUnreadCount();
    const handleNotificationsChanged = () => {
      void loadUnreadCount();
    };
    window.addEventListener(
      "togetha:notifications-changed",
      handleNotificationsChanged,
    );
    return () => {
      active = false;
      window.removeEventListener(
        "togetha:notifications-changed",
        handleNotificationsChanged,
      );
    };
  }, [request, user]);

  const handleSignOut = async () => {
    setSignOutError(null);
    setSigningOut(true);
    try {
      await signOut();
    } catch (error) {
      setSignOutError(
        error instanceof Error ? error.message : "Could not sign out.",
      );
    } finally {
      setSigningOut(false);
    }
  };

  useEffect(() => {
    setMobileMenuOpen(false);
  }, [pathname]);

  useEffect(() => {
    const handleEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMobileMenuOpen(false);
    };
    window.addEventListener("keydown", handleEscape);
    return () => window.removeEventListener("keydown", handleEscape);
  }, []);

  const shellContent = (
    <div
      className={`app-frame${sidebarCollapsed ? " sidebar-collapsed" : ""}${mobileMenuOpen ? " mobile-menu-open" : ""}`}
    >
      <button
        aria-label="Open navigation"
        className="mobile-menu-button"
        onClick={() => setMobileMenuOpen(true)}
        type="button"
      >
        <CalendarHeart size={19} />
        <span>Menu</span>
      </button>
      <button
        aria-label="Close navigation"
        className="mobile-menu-backdrop"
        onClick={() => setMobileMenuOpen(false)}
        tabIndex={mobileMenuOpen ? 0 : -1}
        type="button"
      />
      <aside className="sidebar" aria-label="Application sidebar">
        <button
          aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
          className="sidebar-collapse-button"
          onClick={() => setSidebarCollapsed((collapsed) => !collapsed)}
          type="button"
        >
          {sidebarCollapsed ? <ChevronRight size={17} /> : <ChevronLeft size={17} />}
        </button>
        <Link className="brand" href="/" aria-label="Togetha home">
          <span className="brand-mark">
            <CalendarHeart size={23} strokeWidth={2.2} />
          </span>
          <span>Togetha</span>
        </Link>
        <div className="sidebar-label">Your space</div>
        <nav className="side-nav" aria-label="Main navigation">
          {[...navigation, ...(user?.role === "admin"
            ? [{ label: "Admin", href: "/admin", icon: ShieldCheck }]
            : [])].map(({ label, href, icon: Icon }) => {
            const active =
              pathname === href ||
              (href === "/events" && pathname.startsWith("/events/"));
            return (
              <Link
                className={`nav-link${active ? " nav-link-active" : ""}`}
                href={href}
                key={href}
                aria-current={active ? "page" : undefined}
                aria-label={label}
                data-tooltip={label}
              >
                <Icon size={19} aria-hidden="true" />
                <span>{label}</span>
                {href === "/notifications" && unreadCount > 0 && (
                  <span className="nav-unread" aria-label={`${unreadCount} unread`}>
                    {unreadCount > 99 ? "99+" : unreadCount}
                  </span>
                )}
              </Link>
            );
          })}
        </nav>
        <div className="sidebar-note">
          <Sparkles size={16} />
          <span>Make more room for good plans.</span>
        </div>
        <div className="sidebar-user">
          <span className="avatar">
            {user?.display_name?.slice(0, 1).toUpperCase() ?? <CircleUserRound size={20} />}
          </span>
          <div className="sidebar-user-copy">
            <strong>{user?.display_name ?? "Welcome to Togetha"}</strong>
            <span>{ready ? (user ? "Your account" : "Sign in to get started") : "Checking account…"}</span>
          </div>
          <ChevronDown size={16} className="sidebar-user-chevron" />
        </div>
        {user ? (
          <button
            className="nav-link logout-button"
            disabled={signingOut}
            onClick={() => void handleSignOut()}
            type="button"
            aria-label="Log out"
            data-tooltip="Log out"
          >
            <LogOut size={18} />
            <span>{signingOut ? "Signing out…" : "Log out"}</span>
          </button>
        ) : (
          <Link
            aria-label="Sign in"
            className="nav-link logout-button"
            data-tooltip="Sign in"
            href="/login"
          >
            <CircleUserRound size={18} />
            <span>Sign in</span>
          </Link>
        )}
        {signOutError && <p className="sidebar-error" role="alert">{signOutError}</p>}
      </aside>

      <div className="main-column">
        <header className="topbar">
          <div>
            <span className="topbar-kicker">A little more together</span>
            <span className="topbar-separator">/</span>
            <span className="topbar-current">
              {[...navigation, ...(user?.role === "admin"
                ? [{ label: "Admin", href: "/admin", icon: ShieldCheck }]
                : [])].find((item) => item.href === pathname)?.label ??
                (pathname === "/events/new" ? "Create Event" : "Overview")}
            </span>
          </div>
          {user ? (
            <Link className="topbar-account" href="/settings">
              <span className="avatar avatar-small">{user.display_name.slice(0, 1).toUpperCase()}</span>
              <span>{user.display_name}</span>
            </Link>
          ) : (
            <Link className="button button-small button-outline" href="/login">
              Sign in
            </Link>
          )}
        </header>
        <main className="page-content">{children}</main>
      </div>
    </div>
  );

  return (
    <CloudShader
      className="authenticated-app-cloud-shader"
      cloudColor="#ffffff"
      count={6}
      skyBottomColor="#89cff0"
      skyTopColor="#2f80ed"
      speed={0.45}
    >
      {shellContent}
    </CloudShader>
  );
}
