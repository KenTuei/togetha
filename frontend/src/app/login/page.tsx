import { Suspense } from "react";
import { LoginPage } from "@/features/login-page";

export default function Page() {
  return <Suspense fallback={<div className="panel loading-note">Opening your account…</div>}><LoginPage /></Suspense>;
}
