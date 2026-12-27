import { Bell, Info } from "lucide-react";
import { EmptyState, SectionHeading } from "@/components/event-ui";

export function NotificationsPage() {
  return (
    <div className="page-stack">
      <SectionHeading eyebrow="Stay in the loop" title="Notifications" description="Updates about your events and invitations will live here." />
      <section className="panel">
        <EmptyState icon={<Bell size={24} />} title="No notification feed yet">
          <p>The connected Togetha API does not currently provide a notifications feed, so there are no updates to show here.</p>
          <span className="inline-note"><Info size={15} />No sample or placeholder notifications are shown.</span>
        </EmptyState>
      </section>
    </div>
  );
}
