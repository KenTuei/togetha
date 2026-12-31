"use client";

import { useRef, useState } from "react";
import { Copy, Link2, MessageCircle } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import type { EventRecord } from "@/lib/types";

export function EventSharing({
  event,
  onEventUpdated,
}: {
  event: EventRecord;
  onEventUpdated: (updated: EventRecord) => void;
}) {
  const { request } = useAuth();
  const [open, setOpen] = useState(false);
  const [pendingAction, setPendingAction] = useState<"visibility" | "link" | null>(
    null,
  );
  const pending = pendingAction !== null;
  const pendingRef = useRef(false);
  const [shareUrl, setShareUrl] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const changeVisibility = async () => {
    if (pendingRef.current) return;

    const enabling = event.visibility === "private";
    const confirmed = window.confirm(
      enabling
        ? `Enable sharing for “${event.title}”? This changes visibility from PRIVATE to LINK_ONLY so people with a valid share link can open the event.`
        : `Disable sharing for “${event.title}”? This changes visibility from LINK_ONLY to PRIVATE, and existing general share links will no longer open the event.`,
    );
    if (!confirmed) return;

    pendingRef.current = true;
    setPendingAction("visibility");
    setMessage(null);
    setError(null);
    try {
      const updated = await request<EventRecord>(`/events/${event.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          visibility: enabling ? "link_only" : "private",
        }),
      });
      onEventUpdated(updated);
      setShareUrl(null);
      setMessage(
        enabling
          ? "Sharing enabled. Event visibility is now LINK_ONLY."
          : "Sharing disabled. Existing general share links are inactive while this event is PRIVATE.",
      );
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : "The event visibility could not be changed.",
      );
    } finally {
      pendingRef.current = false;
      setPendingAction(null);
    }
  };

  const createShareLink = async () => {
    if (pendingRef.current) return;

    pendingRef.current = true;
    setPendingAction("link");
    setMessage(null);
    setError(null);
    try {
      const link = await request<{ token: string }>(
        `/events/${event.id}/share-links`,
        {
          method: "POST",
          body: JSON.stringify({}),
        },
      );
      setShareUrl(
        `${window.location.origin}/invitations?token=${encodeURIComponent(link.token)}&type=share`,
      );
      setMessage("Secure share link created.");
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : "A share link could not be created.",
      );
    } finally {
      pendingRef.current = false;
      setPendingAction(null);
    }
  };

  const copyShareLink = async () => {
    if (!shareUrl) return;
    setMessage(null);
    setError(null);
    try {
      await navigator.clipboard.writeText(shareUrl);
      setMessage("Share link copied.");
    } catch {
      setError("Clipboard access was denied. Select and copy the link instead.");
    }
  };

  const panelId = `event-sharing-${event.id}`;

  return (
    <div className="event-sharing">
      <button
        aria-controls={panelId}
        aria-expanded={open}
        className="button button-outline button-small"
        onClick={() => setOpen((current) => !current)}
        type="button"
      >
        <Link2 size={15} />
        {open ? "Close sharing" : "Share"}
      </button>
      {open && (
        <div className="event-sharing-panel" id={panelId}>
          {event.visibility === "private" ? (
            <>
              <p className="muted-copy">
                Enabling sharing changes visibility from PRIVATE to LINK_ONLY.
                Only people with a valid share link can open this event.
              </p>
              <button
                className="button button-outline button-small"
                disabled={pending}
                onClick={() => void changeVisibility()}
                type="button"
              >
                {pendingAction === "visibility" ? "Enabling…" : "Enable sharing"}
              </button>
            </>
          ) : (
            <>
              <p className="muted-copy">
                This event is LINK_ONLY. Create a secure link to share it.
              </p>
              {shareUrl ? (
                <>
                  <div className="share-link-input">
                    <input aria-label="Share link" readOnly value={shareUrl} />
                    <button
                      className="button button-outline button-small"
                      onClick={() => void copyShareLink()}
                      type="button"
                    >
                      <Copy size={14} />
                      Copy link
                    </button>
                  </div>
                  <div className="event-sharing-actions">
                    <a
                      className="button button-outline button-small"
                      href={`https://wa.me/?text=${encodeURIComponent(shareUrl)}`}
                      rel="noopener noreferrer"
                      target="_blank"
                    >
                      <MessageCircle size={15} />
                      Share via WhatsApp
                    </a>
                  </div>
                </>
              ) : (
                <button
                  className="button button-outline button-small"
                  disabled={pending}
                  onClick={() => void createShareLink()}
                  type="button"
                >
                  {pendingAction === "link" ? "Creating link…" : "Create share link"}
                </button>
              )}
              <button
                className="button button-outline button-small"
                disabled={pending}
                onClick={() => void changeVisibility()}
                type="button"
              >
                {pendingAction === "visibility" ? "Updating…" : "Disable sharing"}
              </button>
            </>
          )}
          {message && (
            <p className="event-sharing-message" role="status">
              {message}
            </p>
          )}
          {error && (
            <p className="field-error" role="alert">
              {error}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
