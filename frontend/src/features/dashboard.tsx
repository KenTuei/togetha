"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowRight, Bell, CalendarDays, Mail, Plus, Sparkles } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { EventSharing } from "@/components/event-sharing";
import { EmptyState, EventCard, SectionHeading } from "@/components/event-ui";
import { CloudShader } from "@/components/ui/cloud-shader";
import { useEvents } from "@/components/use-events";

export function Dashboard() {
  const { user, ready, authError } = useAuth();
  const { events, setEvents, loading, error } = useEvents();
  const activeEvents = useMemo(
    () => events.filter((event) => event.status !== "cancelled"),
    [events],
  );
  const [currentTime, setCurrentTime] = useState<number | null>(null);

  useEffect(() => {
    let timeout: ReturnType<typeof setTimeout> | undefined;

    const updateTime = () => {
      if (timeout !== undefined) {
        clearTimeout(timeout);
      }

      const now = Date.now();
      setCurrentTime(now);

      const nextEndTime = activeEvents
        .map((event) => new Date(event.ends_at).getTime())
        .filter((endTime) => Number.isFinite(endTime) && endTime > now)
        .sort((a, b) => a - b)[0];

      if (nextEndTime !== undefined) {
        const delay = Math.min(nextEndTime - now + 1, 2_147_483_647);
        timeout = setTimeout(updateTime, delay);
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
      if (timeout !== undefined) {
        clearTimeout(timeout);
      }
      document.removeEventListener("visibilitychange", handleVisibilityChange);
      window.removeEventListener("focus", updateTime);
    };
  }, [activeEvents]);

  const nextEvents =
    currentTime === null
      ? []
      : activeEvents
          .filter((event) => new Date(event.ends_at).getTime() > currentTime)
          .sort((a, b) => a.starts_at.localeCompare(b.starts_at))
          .slice(0, 3);

  const welcomeBanner = (
    <section className="welcome-banner">
      <div>
        <p className="eyebrow">Good things are better together</p>
        <h1>
          Make a little room
          <br className="desktop-break" /> for good plans.
        </h1>
        <p className="welcome-copy">
          Thoughtful gatherings start with a simple plan. Let’s make your next one happen.
        </p>
        <Link className="button" href="/events/new">
          <Plus size={17} />
          Create an event
        </Link>
      </div>
      <div className="welcome-art" aria-hidden="true">
        <span className="art-orbit orbit-one" />
        <span className="art-orbit orbit-two" />
        <span className="art-calendar">
          <CalendarDays size={57} strokeWidth={1.35} />
        </span>
        <span className="art-sparkle">
          <Sparkles size={25} />
        </span>
        <span className="art-dot art-dot-one" />
        <span className="art-dot art-dot-two" />
      </div>
    </section>
  );

  const dashboardContent = (
    <div className="page-stack">
      {welcomeBanner}

      {authError && (
        <div className="alert alert-error" role="alert">
          {authError}
        </div>
      )}
      <section className="dashboard-grid">
        <div className="panel dashboard-events">
          <SectionHeading
            eyebrow="Your gatherings"
            title="My Events"
            description="Events you create or help organize"
            action={
              <Link className="button button-small" href="/events/new">
                <Plus size={15} />
                Create Event
              </Link>
            }
          />
          {!user ? (
            <EmptyState
              icon={<CalendarDays size={24} />}
              title={ready ? "Your events start here" : "Getting your space ready"}
            >
              <p>
                {ready
                  ? "Sign in to see the events connected to your account."
                  : "Checking your account…"}
              </p>
              {ready && (
                <Link className="inline-link" href="/login">
                  Sign in to continue <ArrowRight size={14} />
                </Link>
              )}
            </EmptyState>
          ) : loading ? (
            <p className="loading-note">Loading your events…</p>
          ) : error ? (
            <div className="alert alert-error" role="alert">
              {error}
            </div>
          ) : nextEvents.length ? (
            <div className="event-list">
              {nextEvents.map((event) => (
                <EventCard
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
            <EmptyState
              icon={<CalendarDays size={24} />}
              title="No upcoming events yet"
            >
              <p>Create your first event and invite your favorite people.</p>
              <Link className="inline-link" href="/events/new">
                Plan a gathering <ArrowRight size={14} />
              </Link>
            </EmptyState>
          )}
          {user && activeEvents.length > 3 && (
            <Link className="panel-footer-link" href="/events">
              See all {activeEvents.length} events <ArrowRight size={15} />
            </Link>
          )}
        </div>

        <aside className="dashboard-rail">
          <div className="panel create-panel">
            <span className="rail-icon">
              <Plus size={20} />
            </span>
            <p className="eyebrow">A fresh start</p>
            <h2>Plan something lovely.</h2>
            <p>Set a time and place, then bring everyone in.</p>
            <Link className="button button-full" href="/events/new">
              Create an event <ArrowRight size={16} />
            </Link>
          </div>
          <div className="panel quick-links-panel">
            <h2>Your inbox</h2>
            <Link className="quick-link" href="/invitations">
              <span className="quick-link-icon">
                <Mail size={18} />
              </span>
              <span>
                <strong>Invitations</strong>
                <small>Open an invitation link</small>
              </span>
              <ArrowRight size={16} />
            </Link>
            <Link className="quick-link" href="/notifications">
              <span className="quick-link-icon">
                <Bell size={18} />
              </span>
              <span>
                <strong>Notifications</strong>
                <small>Notification service status</small>
              </span>
              <ArrowRight size={16} />
            </Link>
          </div>
        </aside>
      </section>
      <p className="page-footnote">
        Your events are loaded securely from your Togetha account.
      </p>
    </div>
  );

  return ready && !user ? (
    <CloudShader
      className="public-cloud-shader"
      cloudColor="#ffffff"
      count={6}
      skyBottomColor="#89cff0"
      skyTopColor="#2f80ed"
      speed={0.45}
    >
      {dashboardContent}
    </CloudShader>
  ) : (
    dashboardContent
  );
}
