import { Suspense } from "react";
import { CalendarPage } from "@/features/calendar-page";

export default function Page() {
  return <Suspense fallback={<div className="panel loading-note">Opening your calendar…</div>}><CalendarPage /></Suspense>;
}
