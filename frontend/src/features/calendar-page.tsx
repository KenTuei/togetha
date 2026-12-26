"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  ArrowRight,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Clock3,
  Link2,
  MapPin,
  Plus,
  UsersRound,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import {
  EmptyState,
  EventStatus,
  SectionHeading,
  formatDate,
  formatTime,
} from "@/components/event-ui";
import { useEvents } from "@/components/use-events";
import type { EventRecord } from "@/lib/types";

type CalendarView = "Month" | "Week" | "Day" | "Agenda";
type EventDayRange = { first: number; last: number };
type EventSelection = { eventId: string; requestedId: string | null };
type ShareState = {
  eventId: string;
  url: string;
  error: string | null;
  copied: boolean;
};

const views: CalendarView[] = ["Month", "Week", "Day", "Agenda"];
const DAY_IN_MILLISECONDS = 24 * 60 * 60 * 1000;

function sameDay(a: Date, b: Date) {
  return (
    a.getFullYear() === b.getFullYear() &&
    a.getMonth() === b.getMonth() &&
    a.getDate() === b.getDate()
  );
}

function calendarDayNumber(date: Date) {
  return Math.floor(
    Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()) /
      DAY_IN_MILLISECONDS,
  );
}

function getEventDayRange(event: EventRecord): EventDayRange | null {
  const start = new Date(event.starts_at);
  const end = new Date(event.ends_at);
  const startTime = start.getTime();
  const endTime = end.getTime();

  if (!Number.isFinite(startTime) || !Number.isFinite(endTime) || endTime <= startTime) {
    return null;
  }

  const first = calendarDayNumber(start);
  const endsAtLocalMidnight =
    end.getHours() === 0 &&
    end.getMinutes() === 0 &&
    end.getSeconds() === 0 &&
    end.getMilliseconds() === 0;
  const last = calendarDayNumber(end) - Number(endsAtLocalMidnight);

  return last >= first ? { first, last } : null;
}

function getEventTimeLabel(
  event: EventRecord,
  date: Date,
  range: EventDayRange | undefined,
) {
  if (event.all_day) return "All day";
  if (range && calendarDayNumber(date) > range.first) return "Continues";
  return formatTime(event.starts_at, event.timezone);
}

export function CalendarPage() {
  const { user, request } = useAuth();
  const { events, loading, error } = useEvents();
  const searchParams = useSearchParams();
  const [view, setView] = useState<CalendarView>("Month");
  const [cursor, setCursor] = useState(() => new Date());
  const [selection, setSelection] = useState<EventSelection | null>(null);
  const [shareState, setShareState] = useState<ShareState | null>(null);
  const [pendingShareEventIds, setPendingShareEventIds] = useState<Set<string>>(
    () => new Set(),
  );
  const [currentTime, setCurrentTime] = useState<number | null>(null);
  const selectedEventIdRef = useRef<string | null>(null);
  const pendingShareEventIdsRef = useRef(new Set<string>());

  const requestedId = searchParams?.get("event") ?? null;
  const visibleEvents = useMemo(
    () => events.filter((event) => event.status !== "cancelled"),
    [events],
  );
  const eventDayRanges = useMemo(() => {
    const ranges = new Map<string, EventDayRange>();
    for (const event of visibleEvents) {
      const range = getEventDayRange(event);
      if (range) ranges.set(event.id, range);
    }
    return ranges;
  }, [visibleEvents]);

  const selectedRequestMatches =
    selection !== null && selection.requestedId === requestedId;
  const preferredSelectedId = selectedRequestMatches
    ? selection.eventId
    : requestedId;
  const selected =
    visibleEvents.find((event) => event.id === preferredSelectedId) ??
    visibleEvents.find((event) => event.id === selection?.eventId) ??
    visibleEvents[0] ??
    null;
  const currentShareState =
    selected && shareState?.eventId === selected.id ? shareState : null;
  const isShareRequestPending = Boolean(
    selected && pendingShareEventIds.has(selected.id),
  );

  useEffect(() => {
    selectedEventIdRef.current = selected?.id ?? null;
  }, [selected?.id]);

  useEffect(() => {
    let timeout: ReturnType<typeof setTimeout> | undefined;

    const updateTime = () => {
      if (timeout !== undefined) clearTimeout(timeout);
      const now = Date.now();
      setCurrentTime(now);

      const nextEndTime = visibleEvents
        .map((event) => new Date(event.ends_at).getTime())
        .filter((endTime) => Number.isFinite(endTime) && endTime > now)
        .sort((a, b) => a - b)[0];

      if (nextEndTime !== undefined) {
        timeout = setTimeout(
          updateTime,
          Math.min(nextEndTime - now + 1, 2_147_483_647),
        );
      }
    };

    const handleVisibilityChange = () => {
      if (document.visibilityState === "visible") {
        updateTime();
      }
    };

    document.addEventListener("visibilitychange", handleVisibilityChange);
    window.addEventListener("focus", updateTime);
    timeout = setTimeout(updateTime, 0);

    return () => {
      if (timeout !== undefined) clearTimeout(timeout);
      document.removeEventListener("visibilitychange", handleVisibilityChange);
      window.removeEventListener("focus", updateTime);
    };
  }, [visibleEvents]);

  const upcomingEvents = useMemo(
    () =>
      currentTime === null
        ? []
        : visibleEvents
            .filter(
              (event) => new Date(event.ends_at).getTime() > currentTime,
            )
            .sort(
              (a, b) =>
                new Date(a.starts_at).getTime() -
                new Date(b.starts_at).getTime(),
            ),
    [currentTime, visibleEvents],
  );

  const moveCursor = (direction: number) => {
    setCursor((current) => {
      const next = new Date(current);
      if (view === "Month") {
        next.setMonth(next.getMonth() + direction);
      } else if (view === "Week") {
        next.setDate(next.getDate() + 7 * direction);
      } else {
        next.setDate(next.getDate() + direction);
      }
      return next;
    });
  };

  const generateShareLink = async (event: EventRecord) => {
    if (pendingShareEventIdsRef.current.has(event.id)) return;

    pendingShareEventIdsRef.current.add(event.id);
    setPendingShareEventIds(new Set(pendingShareEventIdsRef.current));
    if (selectedEventIdRef.current === event.id) {
      setShareState({ eventId: event.id, url: "", error: null, copied: false });
    }

    try {
      const link = await request<{ token: string }>(
        `/events/${event.id}/share-links`,
        {
          method: "POST",
          body: JSON.stringify({}),
        },
      );
      if (selectedEventIdRef.current === event.id) {
        setShareState((current) =>
          current?.eventId === event.id
            ? {
                eventId: event.id,
                url: `${window.location.origin}/invitations?token=${encodeURIComponent(link.token)}&type=share`,
                error: null,
                copied: false,
              }
            : current,
        );
      }
    } catch (cause) {
      if (selectedEventIdRef.current === event.id) {
        setShareState((current) =>
          current?.eventId === event.id
            ? {
                eventId: event.id,
                url: "",
                error:
                  cause instanceof Error
                    ? cause.message
                    : "A share link could not be created.",
                copied: false,
              }
            : current,
        );
      }
    } finally {
      pendingShareEventIdsRef.current.delete(event.id);
      setPendingShareEventIds(new Set(pendingShareEventIdsRef.current));
    }
  };

  const copyShareLink = async (eventId: string, url: string) => {
    if (!url) return;
    try {
      await navigator.clipboard.writeText(url);
      if (selectedEventIdRef.current === eventId) {
        setShareState((current) =>
          current?.eventId === eventId
            ? { ...current, error: null, copied: true }
            : current,
        );
      }
    } catch {
      if (selectedEventIdRef.current === eventId) {
        setShareState((current) =>
          current?.eventId === eventId
            ? {
                ...current,
                error: "Clipboard access was denied. Select and copy the link instead.",
                copied: false,
              }
            : current,
        );
      }
    }
  };

  const dates = useMemo(() => {
    if (view !== "Month") return [];
    const first = new Date(cursor.getFullYear(), cursor.getMonth(), 1);
    const start = new Date(first);
    start.setDate(first.getDate() - first.getDay());
    return Array.from({ length: 42 }, (_, index) => {
      const date = new Date(start);
      date.setDate(start.getDate() + index);
      return date;
    });
  }, [cursor, view]);

  const weekStart = new Date(cursor);
  weekStart.setDate(cursor.getDate() - cursor.getDay());
  const weekDates = Array.from({ length: 7 }, (_, index) => {
    const date = new Date(weekStart);
    date.setDate(weekStart.getDate() + index);
    return date;
  });

  const eventsForDay = (date: Date) => {
    const day = calendarDayNumber(date);
    const eventsById = new Map<string, EventRecord>();
    for (const event of visibleEvents) {
      const range = eventDayRanges.get(event.id);
      if (range && range.first <= day && day <= range.last) {
        eventsById.set(event.id, event);
      }
    }
    return [...eventsById.values()];
  };

  const headingDate =
    view === "Month"
      ? new Intl.DateTimeFormat(undefined, {
          month: "long",
          year: "numeric",
        }).format(cursor)
      : view === "Day"
        ? new Intl.DateTimeFormat(undefined, {
            month: "long",
            day: "numeric",
            year: "numeric",
          }).format(cursor)
        : `${new Intl.DateTimeFormat(undefined, {
            month: "short",
            day: "numeric",
          }).format(weekDates[0])} – ${new Intl.DateTimeFormat(undefined, {
            month: "short",
            day: "numeric",
            year: "numeric",
          }).format(weekDates[6])}`;

  const selectEvent = (event: EventRecord) => {
    setSelection({ eventId: event.id, requestedId });
    setShareState({ eventId: event.id, url: "", error: null, copied: false });
  };

  return (
    <div className="page-stack">
      <SectionHeading
        eyebrow="Make time for each other"
        title="My Calendar"
        description="A clear view of the gatherings you’re planning."
        action={
          <Link className="button" href="/events/new">
            <Plus size={16} />
            Create Event
          </Link>
        }
      />
      {!user ? (
        <div className="panel">
          <EmptyState
            icon={<CalendarDays size={24} />}
            title="Your calendar is personal"
          >
            <p>Sign in to see events connected to your account.</p>
            <Link className="button" href="/login">
              Sign in
            </Link>
          </EmptyState>
        </div>
      ) : (
        <div className="calendar-layout">
          <section className="calendar-main">
            <div className="panel calendar-panel">
              <div className="calendar-toolbar">
                <div
                  className="view-switcher"
                  role="tablist"
                  aria-label="Calendar view"
                >
                  {views.map((item) => (
                    <button
                      aria-selected={view === item}
                      className={`view-tab${view === item ? " view-tab-active" : ""}`}
                      key={item}
                      onClick={() => setView(item)}
                      role="tab"
                      type="button"
                    >
                      {item}
                    </button>
                  ))}
                </div>
                <div className="calendar-legend">
                  <span>
                    <i className="legend-dot legend-created" />
                    My Events
                  </span>
                  <span>
                    <i className="legend-dot legend-going" />
                    Published
                  </span>
                  <span>
                    <i className="legend-dot legend-draft" />
                    Draft
                  </span>
                </div>
              </div>
              <div className="calendar-monthbar">
                <div className="month-navigation">
                  <button
                    className="icon-button"
                    aria-label="Previous period"
                    onClick={() => moveCursor(-1)}
                    type="button"
                  >
                    <ChevronLeft size={19} />
                  </button>
                  <h2>{headingDate}</h2>
                  <button
                    className="icon-button"
                    aria-label="Next period"
                    onClick={() => moveCursor(1)}
                    type="button"
                  >
                    <ChevronRight size={19} />
                  </button>
                </div>
                <button
                  className="button button-outline button-small"
                  onClick={() => setCursor(new Date())}
                  type="button"
                >
                  Today
                </button>
              </div>
              {loading ? (
                <p className="loading-note">Loading your calendar…</p>
              ) : error ? (
                <div className="alert alert-error">{error}</div>
              ) : view === "Month" ? (
                <div className="month-grid">
                  {["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].map(
                    (day) => (
                      <div className="weekday" key={day}>
                        {day}
                      </div>
                    ),
                  )}
                  {dates.map((date) => {
                    const eventsToday = eventsForDay(date);
                    return (
                      <div
                        className={`calendar-cell${date.getMonth() !== cursor.getMonth() ? " calendar-cell-muted" : ""}${sameDay(date, new Date()) ? " calendar-today" : ""}`}
                        key={date.toISOString()}
                      >
                        <button
                          className="day-number"
                          onClick={() => {
                            setCursor(date);
                            setView("Day");
                          }}
                          type="button"
                        >
                          {date.getDate()}
                        </button>
                        {eventsToday.slice(0, 2).map((event) => (
                          <button
                            className={`calendar-event calendar-${event.status}`}
                            key={event.id}
                            onClick={() => selectEvent(event)}
                            type="button"
                          >
                            <i />
                            {event.title}
                            <small>
                              {getEventTimeLabel(
                                event,
                                date,
                                eventDayRanges.get(event.id),
                              )}
                            </small>
                          </button>
                        ))}
                        {eventsToday.length > 2 && (
                          <span className="more-events">
                            +{eventsToday.length - 2} more
                          </span>
                        )}
                      </div>
                    );
                  })}
                </div>
              ) : view === "Week" ? (
                <div className="week-list">
                  {weekDates.map((date) => {
                    const eventsToday = eventsForDay(date);
                    return (
                      <div className="week-row" key={date.toISOString()}>
                        <div className="week-day">
                          <strong>
                            {new Intl.DateTimeFormat(undefined, {
                              weekday: "short",
                            }).format(date)}
                          </strong>
                          <span>{date.getDate()}</span>
                        </div>
                        <div className="week-day-events">
                          {eventsToday.length ? (
                            eventsToday.map((event) => (
                              <button
                                className={`agenda-event calendar-${event.status}`}
                                key={event.id}
                                onClick={() => selectEvent(event)}
                                type="button"
                              >
                                {event.title}
                                <small>
                                  {getEventTimeLabel(
                                    event,
                                    date,
                                    eventDayRanges.get(event.id),
                                  )}
                                </small>
                              </button>
                            ))
                          ) : (
                            <span className="muted-copy">Nothing planned</span>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              ) : view === "Day" ? (
                <div className="day-view">
                  {eventsForDay(cursor).length ? (
                    eventsForDay(cursor).map((event) => (
                      <button
                        className={`agenda-event calendar-${event.status}`}
                        key={event.id}
                        onClick={() => selectEvent(event)}
                        type="button"
                      >
                        <span>
                          {getEventTimeLabel(
                            event,
                            cursor,
                            eventDayRanges.get(event.id),
                          )}
                        </span>
                        <strong>{event.title}</strong>
                        <small>{event.location_name ?? "Location not added"}</small>
                      </button>
                    ))
                  ) : (
                    <EmptyState
                      icon={<CalendarDays size={22} />}
                      title="A little breathing room"
                    >
                      <p>No events scheduled for this day.</p>
                    </EmptyState>
                  )}
                </div>
              ) : (
                <div className="agenda-list">
                  {upcomingEvents.map((event) => (
                    <button
                      className="agenda-row"
                      key={event.id}
                      onClick={() => selectEvent(event)}
                      type="button"
                    >
                      <span className="agenda-date">
                        {formatDate(event.starts_at, {
                          weekday: "short",
                          month: "short",
                          day: "numeric",
                          timeZone: event.timezone,
                        })}
                      </span>
                      <span className="agenda-event-title">
                        <strong>{event.title}</strong>
                        <small>
                          {formatTime(event.starts_at, event.timezone)} ·{" "}
                          {event.location_name ?? "Location to come"}
                        </small>
                      </span>
                      <EventStatus status={event.status} />
                    </button>
                  ))}
                  {!upcomingEvents.length && (
                    <EmptyState
                      icon={<CalendarDays size={22} />}
                      title="Your agenda is open"
                    >
                      <p>No upcoming events are on your calendar.</p>
                    </EmptyState>
                  )}
                </div>
              )}
            </div>
            <section className="panel upcoming-panel">
              <div className="subsection-title">
                <div>
                  <p className="eyebrow">What’s coming up</p>
                  <h2>Upcoming Events</h2>
                </div>
                <Link className="inline-link" href="/events">
                  See all <ArrowRight size={15} />
                </Link>
              </div>
              {upcomingEvents.slice(0, 4).map((event) => (
                <button
                  className="upcoming-row"
                  key={event.id}
                  onClick={() => selectEvent(event)}
                  type="button"
                >
                  <span className="upcoming-date">
                    {formatDate(event.starts_at, {
                      month: "short",
                      day: "numeric",
                      timeZone: event.timezone,
                    })}
                  </span>
                  <span className="upcoming-title">
                    <strong>{event.title}</strong>
                    <small>
                      {formatTime(event.starts_at, event.timezone)}
                      {event.location_name ? ` · ${event.location_name}` : ""}
                    </small>
                  </span>
                  <EventStatus status={event.status} />
                </button>
              ))}
              {!upcomingEvents.length && (
                <p className="muted-copy">
                  There are no upcoming events in your account yet.
                </p>
              )}
            </section>
          </section>

          <aside className="panel selected-event-panel">
            {selected ? (
              <>
                <div className="selected-event-banner">
                  <CalendarDays size={44} strokeWidth={1.2} />
                  <span>Your gathering</span>
                </div>
                <div className="selected-event-content">
                  <div className="selected-title-row">
                    <h2>{selected.title}</h2>
                    <EventStatus status={selected.status} />
                  </div>
                  {selected.description && (
                    <p className="event-description">{selected.description}</p>
                  )}
                  <div className="selected-detail">
                    <CalendarDays size={17} />
                    <span>
                      {formatDate(selected.starts_at, {
                        timeZone: selected.timezone,
                      })}
                      <small>
                        {selected.all_day
                          ? "All day"
                          : `${formatTime(selected.starts_at, selected.timezone)} – ${formatTime(selected.ends_at, selected.timezone)}`}
                      </small>
                    </span>
                  </div>
                  <div className="selected-detail">
                    <MapPin size={17} />
                    <span>
                      {selected.location_name ?? "No location added"}
                      {selected.location_address && (
                        <small>{selected.location_address}</small>
                      )}
                    </span>
                  </div>
                  <div className="selected-detail">
                    <UsersRound size={17} />
                    <span>
                      {selected.capacity
                        ? `Capacity ${selected.capacity}`
                        : "No guest limit set"}
                      <small>Guest RSVP totals aren’t available here yet</small>
                    </span>
                  </div>
                  <div className="selected-detail">
                    <Clock3 size={17} />
                    <span>
                      Reminder settings
                      <small>Reminders are not configured for this event</small>
                    </span>
                  </div>
                  <div className="share-section">
                    <h3>
                      <Link2 size={17} />
                      Share link
                    </h3>
                    {selected.visibility === "link_only" ? (
                      <>
                        <p className="muted-copy">
                          Create a secure invitation link for this event.
                        </p>
                        {currentShareState?.url ? (
                          <div className="share-link-input">
                            <input
                              aria-label="Share link"
                              readOnly
                              value={currentShareState.url}
                            />
                            <button
                              className="button button-small"
                              onClick={() =>
                                void copyShareLink(
                                  selected.id,
                                  currentShareState.url,
                                )
                              }
                              type="button"
                            >
                              {currentShareState.copied
                                ? "Copied!"
                                : "Copy link"}
                            </button>
                          </div>
                        ) : (
                          <button
                            className="button button-outline button-full"
                            disabled={isShareRequestPending}
                            onClick={() => void generateShareLink(selected)}
                            type="button"
                          >
                            {isShareRequestPending
                              ? "Creating link…"
                              : "Create share link"}
                            <ArrowRight size={15} />
                          </button>
                        )}
                      </>
                    ) : (
                      <p className="muted-copy">
                        This event is private. Change visibility to link-only
                        when creating it to share a link.
                      </p>
                    )}
                    {currentShareState?.error && (
                      <p className="field-error" role="alert">
                        {currentShareState.error}
                      </p>
                    )}
                  </div>
                  <Link
                    className="button button-outline button-full"
                    href="/events"
                  >
                    Manage My Events <ArrowRight size={15} />
                  </Link>
                </div>
              </>
            ) : (
              <EmptyState
                icon={<CalendarDays size={24} />}
                title="Select an event"
              >
                <p>Choose an event from your calendar to see its details.</p>
                {!loading && !visibleEvents.length && (
                  <Link className="button" href="/events/new">
                    <Plus size={15} />
                    Create an event
                  </Link>
                )}
              </EmptyState>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}
