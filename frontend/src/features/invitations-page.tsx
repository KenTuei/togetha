"use client";

import { useRef, useState, type FormEvent } from "react";
import { useSearchParams } from "next/navigation";
import { CalendarDays, CheckCircle2, Mail, MapPin, Sparkles } from "lucide-react";
import Link from "next/link";
import { EventStatus, SectionHeading, formatDate, formatTime } from "@/components/event-ui";
import { apiRequest } from "@/lib/api";
import type { EventRecord, RSVPChoice } from "@/lib/types";

type InvitationLinkType = "invitation" | "share";
type LoadedInvitation = {
  token: string;
  linkType: InvitationLinkType;
  lookupId: number;
};

export function InvitationsPage() {
  const searchParams = useSearchParams();
  const [token, setToken] = useState(searchParams?.get("token") ?? "");
  const [linkType, setLinkType] = useState<InvitationLinkType>(
    searchParams?.get("type") === "share" ? "share" : "invitation",
  );
  const [guestName, setGuestName] = useState("");
  const [guestEmail, setGuestEmail] = useState("");
  const [event, setEvent] = useState<EventRecord | null>(null);
  const [loadedInvitation, setLoadedInvitation] =
    useState<LoadedInvitation | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const lookupIdRef = useRef(0);

  const invalidateLoadedInvitation = () => {
    lookupIdRef.current += 1;
    setEvent(null);
    setLoadedInvitation(null);
    setNotice(null);
    setError(null);
    setBusy(false);
  };

  const loadInvitation = async (formEvent: FormEvent<HTMLFormElement>) => {
    formEvent.preventDefault();
    const lookupId = ++lookupIdRef.current;
    setEvent(null);
    setLoadedInvitation(null);
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const formData = new FormData(formEvent.currentTarget);
      const rawToken = String(formData.get("token") ?? token).trim();
      let selectedLinkType = String(formData.get("linkType") ?? "invitation");
      let invitationToken = rawToken;
      if (/^https?:\/\//i.test(rawToken)) {
        try {
          const parsedUrl = new URL(rawToken);
          invitationToken = parsedUrl.searchParams.get("token") ?? "";
          if (parsedUrl.searchParams.get("type") === "share") selectedLinkType = "share";
        } catch {
          throw new Error("Enter a valid invitation link or token.");
        }
      }
      if (!invitationToken) throw new Error("Enter a valid invitation link or token.");
      if (selectedLinkType !== "invitation" && selectedLinkType !== "share") {
        throw new Error("Choose a valid link type.");
      }
      const loadedEvent = await apiRequest<EventRecord>(
        selectedLinkType === "share"
          ? "/share-links/access"
          : "/invitations/access",
        {
          method: "POST",
          body: JSON.stringify({ token: invitationToken }),
        },
      );
      if (lookupId === lookupIdRef.current) {
        setLinkType(selectedLinkType as InvitationLinkType);
        setToken(invitationToken);
        setEvent(loadedEvent);
        setLoadedInvitation({
          token: invitationToken,
          linkType: selectedLinkType as InvitationLinkType,
          lookupId,
        });
      }
    } catch (cause) {
      if (lookupId === lookupIdRef.current) {
        setEvent(null);
        setLoadedInvitation(null);
        setError(
          cause instanceof Error
            ? cause.message
            : "This invitation could not be opened.",
        );
      }
    } finally {
      if (lookupId === lookupIdRef.current) {
        setBusy(false);
      }
    }
  };

  const respond = async (status: RSVPChoice) => {
    const credentials = loadedInvitation;
    if (
      !event ||
      !credentials ||
      credentials.lookupId !== lookupIdRef.current ||
      credentials.token !== token.trim() ||
      credentials.linkType !== linkType
    ) {
      return;
    }

    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await apiRequest(
        credentials.linkType === "share"
          ? "/share-links/respond"
          : "/invitations/respond",
        {
          method: "POST",
          body: JSON.stringify({
            token: credentials.token,
            status,
            ...(credentials.linkType === "share"
              ? { guest_name: guestName, guest_email: guestEmail || null }
              : {}),
          }),
        },
      );
      if (credentials.lookupId === lookupIdRef.current) {
        setNotice(
          status === "declined"
            ? "Your reply has been recorded."
            : `You're marked ${status}.`,
        );
      }
    } catch (cause) {
      if (credentials.lookupId === lookupIdRef.current) {
        setError(
          cause instanceof Error
            ? cause.message
            : "Your reply could not be saved.",
        );
      }
    } finally {
      if (credentials.lookupId === lookupIdRef.current) {
        setBusy(false);
      }
    }
  };

  return (
    <div className="page-stack narrow-page">
      <SectionHeading eyebrow="A place at the table" title="Invitations" description="Open an invitation link and let your host know if you can make it." />
      <div className="panel invitation-panel">
        <div className="form-heading">
          <span className="form-icon"><Mail size={22} /></span>
          <div><h2>Have an invitation link?</h2><p>Paste the invitation link or its token below to view the event.</p></div>
        </div>
        <form className="token-form" onSubmit={(formEvent) => void loadInvitation(formEvent)}>
          <label className="field"><span>Link type</span><select className="form-select" name="linkType" onChange={(formEvent) => { invalidateLoadedInvitation(); setLinkType(formEvent.target.value as InvitationLinkType); }} value={linkType}><option value="invitation">Invitation sent to me</option><option value="share">Share link</option></select></label>
          <label className="field"><span>Invitation link or token</span><input autoComplete="off" name="token" onChange={(formEvent) => { invalidateLoadedInvitation(); setToken(formEvent.target.value); }} placeholder="Paste your link or invitation token" required value={token} /></label>
          <button className="button" disabled={busy} type="submit">{busy ? "Opening…" : "View invitation"}</button>
        </form>
        {error && <div className="alert alert-error" role="alert">{error}</div>}
        {notice && <div className="alert alert-success" role="status"><CheckCircle2 size={17} />{notice}</div>}
        {event && (
          <article className="invitation-event">
            <div className="invitation-event-top"><span className="invitation-icon"><Sparkles size={19} /></span><EventStatus status={event.status} /></div>
            <h2>{event.title}</h2>
            {event.description && <p>{event.description}</p>}
            <div className="event-meta">
              <span><CalendarDays size={16} />{formatDate(event.starts_at, { timeZone: event.timezone })} · {event.all_day ? "All day" : `${formatTime(event.starts_at, event.timezone)} – ${formatTime(event.ends_at, event.timezone)}`}</span>
              {event.location_name && <span><MapPin size={16} />{event.location_name}</span>}
            </div>
            {event.status === "published" ? (
              <>
                {linkType === "share" && <div className="guest-fields"><label className="field"><span>Your name</span><input autoComplete="name" maxLength={120} onChange={(formEvent) => setGuestName(formEvent.target.value)} required value={guestName} /></label><label className="field"><span>Email <small>Optional</small></span><input autoComplete="email" onChange={(formEvent) => setGuestEmail(formEvent.target.value)} type="email" value={guestEmail} /></label></div>}
                <div className="rsvp-actions">
                  <button className="button" disabled={busy || (linkType === "share" && !guestName.trim())} onClick={() => void respond("going")} type="button">I’m going</button>
                  <button className="button button-outline" disabled={busy || (linkType === "share" && !guestName.trim())} onClick={() => void respond("maybe")} type="button">Maybe</button>
                  <button className="text-button" disabled={busy || (linkType === "share" && !guestName.trim())} onClick={() => void respond("declined")} type="button">Can’t make it</button>
                </div>
              </>
            ) : <p className="muted-copy">This event is not accepting replies right now.</p>}
          </article>
        )}
        <p className="support-note">The current service supports opening and responding to direct invitations and share links. An invitation inbox is not available yet.</p>
      </div>
      <Link className="back-link" href="/">Back to your dashboard</Link>
    </div>
  );
}
