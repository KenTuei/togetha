"use client";

import {
  ArrowRight,
  CalendarDays,
  Clock3,
  MapPin,
  MoreHorizontal,
} from "lucide-react";
import Link from "next/link";
import type { EventRecord } from "@/lib/types";

export function formatDate(date: string, options?: Intl.DateTimeFormatOptions) {
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
    ...options,
  }).format(new Date(date));
}

export function formatTime(date: string, timeZone?: string) {
  return new Intl.DateTimeFormat(undefined, {
    hour: "numeric",
    minute: "2-digit",
    timeZone,
  }).format(new Date(date));
}

export function EventStatus({ status }: { status: EventRecord["status"] }) {
  return <span className={`status-pill status-${status}`}>{status}</span>;
}

export function EventCard({
  event,
  actions,
  footer,
}: {
  event: EventRecord;
  actions?: React.ReactNode;
  footer?: React.ReactNode;
}) {
  return (
    <article className="event-card">
      <div className="event-date-tile" aria-hidden="true">
        <span>{formatDate(event.starts_at, { month: "short", timeZone: event.timezone }).toUpperCase()}</span>
        <strong>{new Intl.DateTimeFormat(undefined, { day: "numeric", timeZone: event.timezone }).format(new Date(event.starts_at))}</strong>
      </div>
      <div className="event-card-body">
        <div className="event-title-row">
          <h3>{event.title}</h3>
          <EventStatus status={event.status} />
        </div>
        {event.description && <p className="event-description">{event.description}</p>}
        <div className="event-meta">
          <span><CalendarDays size={15} />{formatDate(event.starts_at, { timeZone: event.timezone })}</span>
          <span><Clock3 size={15} />{event.all_day ? "All day" : `${formatTime(event.starts_at, event.timezone)} – ${formatTime(event.ends_at, event.timezone)}`}</span>
          {event.location_name && <span><MapPin size={15} />{event.location_name}</span>}
        </div>
        {footer && <div className="event-card-footer">{footer}</div>}
      </div>
      <div className="event-card-actions">
        {actions ?? (
          <Link className="icon-link" href={`/calendar?event=${event.id}`} aria-label={`View ${event.title} in calendar`}>
            <ArrowRight size={17} />
          </Link>
        )}
      </div>
    </article>
  );
}

export function EmptyState({
  icon,
  title,
  children,
}: {
  icon: React.ReactNode;
  title: string;
  children: React.ReactNode;
}) {
  return (
    <div className="empty-state">
      <span className="empty-icon">{icon}</span>
      <h3>{title}</h3>
      <div>{children}</div>
    </div>
  );
}

export function SectionHeading({
  eyebrow,
  title,
  description,
  action,
}: {
  eyebrow?: string;
  title: string;
  description?: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="section-heading">
      <div>
        {eyebrow && <p className="eyebrow">{eyebrow}</p>}
        <h1>{title}</h1>
        {description && <p className="section-description">{description}</p>}
      </div>
      {action}
    </div>
  );
}

export function EventActions({
  event,
  onChange,
  busy,
}: {
  event: EventRecord;
  onChange: (event: EventRecord, action: "publish" | "cancel") => void;
  busy: boolean;
}) {
  if (event.status === "cancelled") return <span className="muted-copy">Closed</span>;
  return (
    <div className="action-group">
      {event.status === "draft" && (
        <button className="text-button" disabled={busy} onClick={() => onChange(event, "publish")} type="button">
          Publish
        </button>
      )}
      <button
        className="icon-link"
        disabled={busy}
        onClick={() => onChange(event, "cancel")}
        type="button"
        aria-label={`Cancel ${event.title}`}
        title="Cancel event"
      >
        <MoreHorizontal size={18} />
      </button>
    </div>
  );
}
