"use client";

import { useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { CalendarDays, Check, Clock3, MapPin, Sparkles } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import type { EventRecord } from "@/lib/types";

function localDateTime(date: Date) {
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000);
  return local.toISOString().slice(0, 16);
}

export function EventForm() {
  const router = useRouter();
  const { user, ready, request } = useAuth();
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [startsAt, setStartsAt] = useState(() => localDateTime(new Date(Date.now() + 86_400_000)));
  const [endsAt, setEndsAt] = useState(() => localDateTime(new Date(Date.now() + 90_000_000)));
  const [location, setLocation] = useState("");
  const [visibility, setVisibility] = useState<"private" | "link_only">("private");
  const [publishNow, setPublishNow] = useState(true);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
      if (new Date(endsAt).getTime() <= new Date(startsAt).getTime()) {
        throw new Error("The end time must be later than the start time.");
      }
      const created = await request<EventRecord>("/events", {
        method: "POST",
        body: JSON.stringify({
          title,
          description: description || null,
          visibility,
          starts_at: new Date(startsAt).toISOString(),
          ends_at: new Date(endsAt).toISOString(),
          timezone,
          all_day: false,
          location_name: location || null,
        }),
      });

      if (publishNow) {
        try {
          await request<EventRecord>(`/events/${created.id}/publish`, { method: "POST" });
        } catch (publishError) {
          setNotice(
            `Your event was saved as a draft, but could not be published: ${
              publishError instanceof Error ? publishError.message : "Please try again."
            }`,
          );
          setSaved(true);
          return;
        }
      } else {
        setNotice("Your event has been saved as a draft.");
        setSaved(true);
        return;
      }
      router.push("/events");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Your event could not be saved.");
    } finally {
      setBusy(false);
    }
  };

  if (!ready) {
    return (
      <p className="loading-note" role="status">
        Checking your account…
      </p>
    );
  }

  if (!user) {
    return (
      <div className="auth-prompt">
        <Sparkles size={22} />
        <h2>Sign in to create an event</h2>
        <p>Your plans are saved to your Togetha account.</p>
        <button className="button" onClick={() => router.push("/login")} type="button">Sign in</button>
      </div>
    );
  }

  return (
    <form className="event-form panel" onSubmit={(event) => void submit(event)}>
      <div className="form-heading">
        <span className="form-icon"><CalendarDays size={23} /></span>
        <div>
          <h2>Bring your people together</h2>
          <p>Start with the details. You can update them later.</p>
        </div>
      </div>
      {error && <div className="alert alert-error" role="alert">{error}</div>}
      {notice && <div className="alert alert-success" role="status">{notice}</div>}
      {saved && <button className="button button-outline" onClick={() => router.push("/events")} type="button">View My Events</button>}
      <label className="field">
        <span>Event name <b>*</b></span>
        <input autoComplete="off" maxLength={200} onChange={(event) => setTitle(event.target.value)} placeholder="e.g. Sunday in the garden" required value={title} />
      </label>
      <label className="field">
        <span>A few details <small>Optional</small></span>
        <textarea maxLength={10_000} onChange={(event) => setDescription(event.target.value)} placeholder="What are you planning?" rows={3} value={description} />
      </label>
      <div className="field-grid">
        <label className="field">
          <span><CalendarDays size={15} />Starts</span>
          <input onChange={(event) => setStartsAt(event.target.value)} required type="datetime-local" value={startsAt} />
        </label>
        <label className="field">
          <span><Clock3 size={15} />Ends</span>
          <input onChange={(event) => setEndsAt(event.target.value)} required type="datetime-local" value={endsAt} />
        </label>
      </div>
      <label className="field">
        <span><MapPin size={15} />Location <small>Optional</small></span>
        <input maxLength={200} onChange={(event) => setLocation(event.target.value)} placeholder="Add a place" value={location} />
      </label>
      <fieldset className="field visibility-field">
        <legend>Who can see it?</legend>
        <label className={`choice-card${visibility === "private" ? " choice-active" : ""}`}>
          <input checked={visibility === "private"} name="visibility" onChange={() => setVisibility("private")} type="radio" value="private" />
          <span><strong>Private</strong><small>Just you and invited guests</small></span>
        </label>
        <label className={`choice-card${visibility === "link_only" ? " choice-active" : ""}`}>
          <input checked={visibility === "link_only"} name="visibility" onChange={() => setVisibility("link_only")} type="radio" value="link_only" />
          <span><strong>Link only</strong><small>Anyone with your link</small></span>
        </label>
      </fieldset>
      <label className="publish-option">
        <input checked={publishNow} onChange={(event) => setPublishNow(event.target.checked)} type="checkbox" />
        <span className="checkmark"><Check size={13} /></span>
        <span><strong>Publish when I create it</strong><small>You can also keep this as a draft.</small></span>
      </label>
      <button className="button form-submit" disabled={busy || saved} type="submit">
        {busy ? "Saving your event…" : publishNow ? "Create and publish event" : "Save as draft"}
        {!busy && <span aria-hidden="true">→</span>}
      </button>
    </form>
  );
}
