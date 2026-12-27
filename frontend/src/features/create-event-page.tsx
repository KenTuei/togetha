import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { EventForm } from "@/components/event-form";
import { SectionHeading } from "@/components/event-ui";

export function CreateEventPage() {
  return (
    <div className="page-stack narrow-page">
      <Link className="back-link" href="/events"><ArrowLeft size={15} />Back to My Events</Link>
      <SectionHeading eyebrow="Start with the details" title="Create an Event" description="Make a plan, then invite the people you love." />
      <EventForm />
    </div>
  );
}
