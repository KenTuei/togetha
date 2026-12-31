"use client";

import { BellRing, CalendarClock, Clock3, Pencil, Plus, Trash2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { useAuth } from "@/components/auth-provider";
import { useEvents } from "@/components/use-events";
import { EmptyState, SectionHeading, formatDate, formatTime } from "@/components/event-ui";
import type {
  EventReminderRecord,
  PersonalReminderRecord,
} from "@/lib/types";

type ReminderKind = "event" | "personal";
type ReminderEdit = {
  kind: ReminderKind;
  id: string;
  eventId: string;
  minutesBefore: number;
  remindAt: string;
};

function localDateTime(date: Date) {
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000);
  return local.toISOString().slice(0, 16);
}

function reminderStatus(reminder: {
  sent_at: string | null;
  cancelled_at: string | null;
  remind_at: string;
}) {
  if (reminder.cancelled_at) return "Cancelled";
  if (reminder.sent_at) return "Sent";
  if (new Date(reminder.remind_at).getTime() <= Date.now()) return "Due";
  return "Scheduled";
}

export function RemindersPage() {
  const { user, ready, request } = useAuth();
  const { events, loading: eventsLoading, error: eventsError } = useEvents();
  const [eventReminders, setEventReminders] = useState<EventReminderRecord[]>([]);
  const [personalReminders, setPersonalReminders] = useState<PersonalReminderRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [eventId, setEventId] = useState("");
  const [minutesBefore, setMinutesBefore] = useState(30);
  const [personalEventId, setPersonalEventId] = useState("");
  const [personalTime, setPersonalTime] = useState(() =>
    localDateTime(new Date(Date.now() + 86_400_000)),
  );
  const [editing, setEditing] = useState<ReminderEdit | null>(null);
  const [busy, setBusy] = useState(false);

  const eventTitles = useMemo(
    () => new Map(events.map((event) => [event.id, event.title])),
    [events],
  );

  const loadReminders = useCallback(async () => {
    if (!user) return;
    setLoading(true);
    setError(null);
    try {
      const personal = await request<PersonalReminderRecord[]>("/me/reminders");
      const eventLists = await Promise.all(
        events.map(async (event) => {
          try {
            return await request<EventReminderRecord[]>(
              `/events/${event.id}/reminders`,
            );
          } catch {
            return [];
          }
        }),
      );
      setPersonalReminders(personal);
      setEventReminders(eventLists.flat());
      if (events.length) {
        setEventId((current) => current || events[0].id);
        setPersonalEventId((current) => current || events[0].id);
      }
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : "Reminders could not be loaded.",
      );
    } finally {
      setLoading(false);
    }
  }, [events, request, user]);

  useEffect(() => {
    if (ready && user && !eventsLoading && !eventsError) {
      void loadReminders();
    }
  }, [eventsError, eventsLoading, loadReminders, ready, user]);

  const createEventReminder = async (formEvent: FormEvent<HTMLFormElement>) => {
    formEvent.preventDefault();
    if (!eventId) return;
    setBusy(true);
    setError(null);
    try {
      await request<EventReminderRecord>(`/events/${eventId}/reminders`, {
        method: "POST",
        body: JSON.stringify({ minutes_before: minutesBefore }),
      });
      await loadReminders();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The reminder could not be created.");
    } finally {
      setBusy(false);
    }
  };

  const createPersonalReminder = async (formEvent: FormEvent<HTMLFormElement>) => {
    formEvent.preventDefault();
    if (!personalEventId) return;
    setBusy(true);
    setError(null);
    try {
      await request<PersonalReminderRecord>(
        `/events/${personalEventId}/my-reminders`,
        {
          method: "POST",
          body: JSON.stringify({
            remind_at: new Date(personalTime).toISOString(),
          }),
        },
      );
      await loadReminders();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The reminder could not be created.");
    } finally {
      setBusy(false);
    }
  };

  const saveEdit = async (formEvent: FormEvent<HTMLFormElement>) => {
    formEvent.preventDefault();
    if (!editing) return;
    setBusy(true);
    setError(null);
    try {
      if (editing.kind === "event") {
        await request<EventReminderRecord>(
          `/events/${editing.eventId}/reminders/${editing.id}`,
          {
            method: "PATCH",
            body: JSON.stringify({ minutes_before: editing.minutesBefore }),
          },
        );
      } else {
        await request<PersonalReminderRecord>(
          `/me/reminders/${editing.id}`,
          {
            method: "PATCH",
            body: JSON.stringify({
              remind_at: new Date(editing.remindAt).toISOString(),
            }),
          },
        );
      }
      setEditing(null);
      await loadReminders();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The reminder could not be updated.");
    } finally {
      setBusy(false);
    }
  };

  const deleteReminder = async (kind: ReminderKind, reminder: EventReminderRecord | PersonalReminderRecord) => {
    if (!window.confirm("Delete this reminder?")) return;
    setBusy(true);
    setError(null);
    try {
      const path =
        kind === "event"
          ? `/events/${reminder.event_id}/reminders/${reminder.id}`
          : `/me/reminders/${reminder.id}`;
      await request(path, { method: "DELETE" });
      await loadReminders();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The reminder could not be deleted.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page-stack">
      <SectionHeading
        description="Create and manage event-wide and personal reminders."
        eyebrow="A timely nudge"
        title="Reminders"
      />

      {!ready ? (
        <div className="panel"><p className="loading-note">Checking your account…</p></div>
      ) : !user ? (
        <div className="panel">
          <EmptyState icon={<BellRing size={24} />} title="Sign in to manage reminders">
            <p>Personal reminders and event reminders are connected to your account.</p>
          </EmptyState>
        </div>
      ) : (
        <>
          {error && <div className="alert alert-error" role="alert">{error}</div>}
          <div className="reminder-create-grid">
            <form className="panel reminder-form" onSubmit={(formEvent) => void createEventReminder(formEvent)}>
              <div className="form-heading">
                <span className="form-icon"><CalendarClock size={22} /></span>
                <div><h2>Event reminder</h2><p>Notify everyone eligible for an event.</p></div>
              </div>
              <label className="field">
                <span>Event</span>
                <select disabled={busy || events.length === 0} onChange={(formEvent) => setEventId(formEvent.target.value)} value={eventId}>
                  {events.map((event) => <option key={event.id} value={event.id}>{event.title}</option>)}
                </select>
              </label>
              <label className="field">
                <span>Minutes before start</span>
                <input max={43200} min={5} onChange={(formEvent) => setMinutesBefore(Number(formEvent.target.value))} required type="number" value={minutesBefore} />
              </label>
              <button className="button" disabled={busy || !eventId} type="submit"><Plus size={15} />Create event reminder</button>
            </form>

            <form className="panel reminder-form" onSubmit={(formEvent) => void createPersonalReminder(formEvent)}>
              <div className="form-heading">
                <span className="form-icon"><Clock3 size={22} /></span>
                <div><h2>Personal reminder</h2><p>Set a reminder just for you.</p></div>
              </div>
              <label className="field">
                <span>Event</span>
                <select disabled={busy || events.length === 0} onChange={(formEvent) => setPersonalEventId(formEvent.target.value)} value={personalEventId}>
                  {events.map((event) => <option key={event.id} value={event.id}>{event.title}</option>)}
                </select>
              </label>
              <label className="field">
                <span>Remind at</span>
                <input onChange={(formEvent) => setPersonalTime(formEvent.target.value)} required type="datetime-local" value={personalTime} />
              </label>
              <button className="button" disabled={busy || !personalEventId} type="submit"><Plus size={15} />Create personal reminder</button>
            </form>
          </div>

          {editing && (
            <form className="panel reminder-edit-form" onSubmit={(formEvent) => void saveEdit(formEvent)}>
              <div>
                <strong>Edit {editing.kind === "event" ? "event" : "personal"} reminder</strong>
                <span>{eventTitles.get(editing.eventId) ?? "Selected event"}</span>
              </div>
              {editing.kind === "event" ? (
                <label className="field">
                  <span>Minutes before start</span>
                  <input max={43200} min={5} onChange={(formEvent) => setEditing({ ...editing, minutesBefore: Number(formEvent.target.value) })} required type="number" value={editing.minutesBefore} />
                </label>
              ) : (
                <label className="field">
                  <span>Remind at</span>
                  <input onChange={(formEvent) => setEditing({ ...editing, remindAt: formEvent.target.value })} required type="datetime-local" value={editing.remindAt} />
                </label>
              )}
              <div className="reminder-edit-actions">
                <button className="button" disabled={busy} type="submit">Save changes</button>
                <button className="button button-outline" disabled={busy} onClick={() => setEditing(null)} type="button">Cancel</button>
              </div>
            </form>
          )}

          {loading || eventsLoading ? (
            <div className="panel"><p className="loading-note">Loading reminders…</p></div>
          ) : eventsError ? (
            <div className="alert alert-error" role="alert">{eventsError}</div>
          ) : eventReminders.length === 0 && personalReminders.length === 0 ? (
            <div className="panel">
              <EmptyState icon={<BellRing size={24} />} title="No reminders yet">
                <p>Create an event-wide or personal reminder above.</p>
              </EmptyState>
            </div>
          ) : (
            <section className="panel reminder-list">
              {[...eventReminders.map((reminder) => ({ kind: "event" as const, reminder })),
                ...personalReminders.map((reminder) => ({ kind: "personal" as const, reminder }))]
                .sort((a, b) => a.reminder.remind_at.localeCompare(b.reminder.remind_at))
                .map(({ kind, reminder }) => (
                  <article className="reminder-row" key={`${kind}-${reminder.id}`}>
                    <span className="reminder-row-icon">{kind === "event" ? <CalendarClock size={19} /> : <BellRing size={19} />}</span>
                    <div className="reminder-row-copy">
                      <div className="reminder-row-title">
                        <h2>{eventTitles.get(reminder.event_id) ?? "Event reminder"}</h2>
                        <span className={`reminder-status reminder-status-${reminderStatus(reminder).toLowerCase()}`}>{reminderStatus(reminder)}</span>
                      </div>
                      <p>{kind === "event" ? "Event-wide reminder" : "Personal reminder"} · {formatDate(reminder.remind_at)} at {formatTime(reminder.remind_at)}</p>
                    </div>
                    <div className="reminder-row-actions">
                      <button
                        aria-label="Edit reminder"
                        className="icon-link"
                        disabled={busy || Boolean(reminder.sent_at) || Boolean(reminder.cancelled_at)}
                        onClick={() => setEditing({
                          kind,
                          id: reminder.id,
                          eventId: reminder.event_id,
                          minutesBefore: kind === "event"
                            ? Math.max(
                                5,
                                Math.round(
                                  (new Date(events.find((event) => event.id === reminder.event_id)?.starts_at ?? reminder.remind_at).getTime()
                                    - new Date(reminder.remind_at).getTime()) /
                                    60_000,
                                ),
                              )
                            : 30,
                          remindAt: localDateTime(new Date(reminder.remind_at)),
                        })}
                        type="button"
                      >
                        <Pencil size={16} />
                      </button>
                      <button aria-label="Delete reminder" className="icon-link reminder-delete" disabled={busy} onClick={() => void deleteReminder(kind, reminder)} type="button"><Trash2 size={16} /></button>
                    </div>
                  </article>
                ))}
            </section>
          )}
        </>
      )}
    </div>
  );
}
