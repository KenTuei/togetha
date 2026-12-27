"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import type { EventRecord } from "@/lib/types";

type EventSession = {
  userId: string;
  fetchEvents: () => Promise<EventRecord[]>;
};

type EventState = {
  session: EventSession | null;
  events: EventRecord[];
  loading: boolean;
  error: string | null;
};

export function useEvents() {
  const { request, ready, user } = useAuth();
  const [eventState, setEventState] = useState<EventState>({
    session: null,
    events: [],
    loading: false,
    error: null,
  });
  const activeSessionRef = useRef<EventSession | null>(null);
  const requestIdRef = useRef(0);

  const fetchEvents = useCallback(
    () => request<EventRecord[]>("/events"),
    [request],
  );
  const session = useMemo(
    () => (ready && user ? { userId: user.id, fetchEvents } : null),
    [fetchEvents, ready, user],
  );

  const loadEvents = useCallback(
    async (currentSession: EventSession, requestId: number) => {
      try {
        const events = await currentSession.fetchEvents();
        if (
          requestIdRef.current === requestId &&
          activeSessionRef.current === currentSession
        ) {
          setEventState({
            session: currentSession,
            events,
            loading: false,
            error: null,
          });
        }
      } catch (cause) {
        if (
          requestIdRef.current === requestId &&
          activeSessionRef.current === currentSession
        ) {
          setEventState({
            session: currentSession,
            events: [],
            loading: false,
            error:
              cause instanceof Error
                ? cause.message
                : "Events could not be loaded.",
          });
        }
      }
    },
    [],
  );

  useEffect(() => {
    if (!session) {
      activeSessionRef.current = null;
      requestIdRef.current += 1;
      return;
    }

    activeSessionRef.current = session;
    const requestId = ++requestIdRef.current;
    void loadEvents(session, requestId);

    return () => {
      if (activeSessionRef.current === session) {
        activeSessionRef.current = null;
      }
      if (requestIdRef.current === requestId) {
        requestIdRef.current += 1;
      }
    };
  }, [loadEvents, session]);

  const reload = useCallback(async () => {
    if (!session || activeSessionRef.current !== session) return;

    const requestId = ++requestIdRef.current;
    setEventState((current) => ({
      session,
      events: current.session === session ? current.events : [],
      loading: true,
      error: null,
    }));
    await loadEvents(session, requestId);
  }, [loadEvents, session]);

  const setEvents = useCallback(
    (update: EventRecord[] | ((current: EventRecord[]) => EventRecord[])) => {
      if (!session || activeSessionRef.current !== session) return;

      setEventState((current) => ({
        ...current,
        session,
        events:
          typeof update === "function"
            ? update(current.session === session ? current.events : [])
            : update,
      }));
    },
    [session],
  );

  const isCurrentSession = Boolean(session && eventState.session === session);

  return {
    events: isCurrentSession ? eventState.events : [],
    setEvents,
    loading: Boolean(session && (!isCurrentSession || eventState.loading)),
    error: isCurrentSession ? eventState.error : null,
    reload,
  };
}
