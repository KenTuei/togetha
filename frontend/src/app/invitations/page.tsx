import { Suspense } from "react";
import { InvitationsPage } from "@/features/invitations-page";

export default function Page() {
  return <Suspense fallback={<div className="panel loading-note">Opening invitations…</div>}><InvitationsPage /></Suspense>;
}
