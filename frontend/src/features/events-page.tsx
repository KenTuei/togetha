"use client";

import Link from "next/link";
import { CalendarDays, Plus } from "lucide-react";
import { useRef, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { EventSharing } from "@/components/event-sharing";
import { EmptyState, EventActions, EventCard, SectionHeading } from "@/components/event-ui";
import { useEvents } from "@/components/use-events";
import type { EventRecord } from "@/lib/types";

export function EventsPage() {
  const { user, ready, request } = useAuth();
  const { events, setEvents, loading, error, reload } = useEvents();
  const [busyIds, setBusyIds] = useState<Set<string>>(() => new Set());
  const busyIdsRef = useRef(new Set<string>());
  const [actionError, setActionError] = useState<string | null>(null);

  const changeEvent = async (event: EventRecord, action: "publish" | "cancel") => {
    if (busyIdsRef.current.has(event.id)) return;
    if (
      action === "cancel" &&
      !window.confirm(`Cancel “${event.title}”? This cannot be undone.`)
    ) {
      return;
    }

    busyIdsRef.current.add(event.id);
    setBusyIds(new Set(busyIdsRef.current));
    setActionError(null);
    try {
      const updated = await request<EventRecord>(
        `/events/${event.id}/${action}`,
        { method: "POST" },
      );
      setEvents((current) => current.map((item) => item.id === updated.id ? updated : item));
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : "The event could not be updated.");
    } finally {
      busyIdsRef.current.delete(event.id);
      setBusyIds((current) => {
        const next = new Set(current);
        if (!busyIdsRef.current.has(event.id)) {
          next.delete(event.id);
        }
        return next;
      });
    }
  };

  return (
    <div className="page-stack">
      <SectionHeading
        eyebrow="The plans you’re making"
        title="My Events"
        description="Create, share and keep track of your gatherings."
        action={<Link className="button" href="/events/new"><Plus size={17} />Create Event</Link>}
      />
      {!ready ? (
        <div className="panel">
          <p className="loading-note" role="status">Checking your account…</p>
        </div>
      ) : !user ? (
        <div className="panel"><EmptyState icon={<CalendarDays size={24} />} title="Sign in to see your events"><p>Your events are private to your Togetha account.</p><Link className="button" href="/login">Sign in</Link></EmptyState></div>
      ) : (
        <>
          {actionError && <div className="alert alert-error" role="alert">{actionError}</div>}
          {loading ? (
            <div className="panel"><p className="loading-note">Loading your events…</p></div>
          ) : error ? (
            <div className="panel"><div className="alert alert-error" role="alert">{error}</div><button className="button button-outline" onClick={() => void reload()} type="button">Try again</button></div>
          ) : events.length ? (
            <div className="event-list panel event-list-panel">
              {events.map((event) => (
                <EventCard
                  actions={
                    <EventActions
                      event={event}
                      onChange={changeEvent}
                      busy={busyIds.has(event.id)}
                    />
                  }
                  event={event}
                  footer={
                    event.status === "published" ? (
                      <EventSharing
                        event={event}
                        onEventUpdated={(updated) =>
                          setEvents((current) =>
                            current.map((item) =>
                              item.id === updated.id ? updated : item,
                            ),
                          )
                        }
                      />
                    ) : undefined
                  }
                  key={event.id}
                />
              ))}
            </div>
          ) : (
            <div className="panel">
              <EmptyState icon={<CalendarDays size={24} />} title="Your next gathering is waiting">
                <p>Events you create will appear here. Start with the people and plans that matter to you.</p>
                <Link className="button" href="/events/new"><Plus size={16} />Create your first event</Link>
              </EmptyState>
            </div>
          )}
        </>
      )}
    </div>
  );
}
