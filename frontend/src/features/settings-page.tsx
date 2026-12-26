"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { CircleUserRound, KeyRound, LogOut, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { EmptyState, SectionHeading } from "@/components/event-ui";

export function SettingsPage() {
  const router = useRouter();
  const { user, ready, signOut } = useAuth();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const logout = async () => {
    setError(null);
    setBusy(true);
    try {
      await signOut();
      router.push("/login");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Sign out could not be completed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page-stack narrow-page">
      <SectionHeading eyebrow="Your Togetha account" title="Settings" description="Manage your account and sign-in details." />
      {error && <div className="alert alert-error" role="alert">{error}</div>}
      {!user ? (
        <div className="panel"><EmptyState icon={<CircleUserRound size={24} />} title={ready ? "Sign in to manage your account" : "Checking your account"}><p>Account details are available after you sign in.</p>{ready && <Link className="button" href="/login">Sign in</Link>}</EmptyState></div>
      ) : (
        <div className="panel settings-panel">
          <div className="settings-person">
            <span className="avatar avatar-large">{user.display_name.slice(0, 1).toUpperCase()}</span>
            <div><h2>{user.display_name}</h2><p>{user.email}</p></div>
          </div>
          <div className="settings-row"><span className="settings-row-icon"><CircleUserRound size={18} /></span><span><strong>Display name</strong><small>{user.display_name}</small></span></div>
          <div className="settings-row"><span className="settings-row-icon"><KeyRound size={18} /></span><span><strong>Email address</strong><small>{user.email}</small></span></div>
          <div className="settings-row"><span className="settings-row-icon"><ShieldCheck size={18} /></span><span><strong>Account status</strong><small>{user.is_active ? "Active" : "Inactive"}</small></span><span className={`status-pill ${user.is_active ? "status-published" : "status-cancelled"}`}>{user.is_active ? "Active" : "Inactive"}</span></div>
          <p className="support-note">Profile editing and password changes are not currently available from the connected API.</p>
          <button className="button button-outline" disabled={busy} onClick={() => void logout()} type="button"><LogOut size={16} />{busy ? "Signing out…" : "Log out"}</button>
        </div>
      )}
    </div>
  );
}
