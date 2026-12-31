"use client";

import { Bell, CheckCheck, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { EmptyState, SectionHeading, formatDate } from "@/components/event-ui";
import type {
  NotificationPage,
  NotificationRecord,
  UnreadNotificationCount,
} from "@/lib/types";

const PAGE_SIZE = 25;

function notificationIconLabel(type: NotificationRecord["notification_type"]) {
  return type.replaceAll("_", " ");
}

export function NotificationsPage() {
  const { user, ready, request } = useAuth();
  const [notifications, setNotifications] = useState<NotificationRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [unreadCount, setUnreadCount] = useState(0);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busyIds, setBusyIds] = useState<Set<string>>(() => new Set());
  const [markingAll, setMarkingAll] = useState(false);

  const loadNotifications = useCallback(async () => {
    if (!user) return;
    setLoading(true);
    setError(null);
    try {
      const [page, unread] = await Promise.all([
        request<NotificationPage>(
          `/notifications?offset=0&limit=${PAGE_SIZE}`,
        ),
        request<UnreadNotificationCount>("/notifications/unread-count"),
      ]);
      setNotifications(page.items);
      setTotal(page.total);
      setUnreadCount(unread.count);
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : "Notifications could not be loaded.",
      );
    } finally {
      setLoading(false);
    }
  }, [request, user]);

  const loadMore = async () => {
    if (loadingMore || notifications.length >= total) return;
    setLoadingMore(true);
    setError(null);
    try {
      const page = await request<NotificationPage>(
        `/notifications?offset=${notifications.length}&limit=${PAGE_SIZE}`,
      );
      setNotifications((current) => [...current, ...page.items]);
      setTotal(page.total);
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : "More notifications could not be loaded.",
      );
    } finally {
      setLoadingMore(false);
    }
  };

  useEffect(() => {
    if (ready && user) void loadNotifications();
  }, [loadNotifications, ready, user]);

  const markRead = async (notificationId: string) => {
    if (busyIds.has(notificationId)) return;
    setBusyIds((current) => new Set(current).add(notificationId));
    setError(null);
    try {
      const updated = await request<NotificationRecord>(
        `/notifications/${notificationId}/read`,
        { method: "PATCH" },
      );
      setNotifications((current) =>
        current.map((item) => (item.id === updated.id ? updated : item)),
      );
      setUnreadCount((current) => Math.max(0, current - 1));
      window.dispatchEvent(new Event("togetha:notifications-changed"));
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : "The notification could not be marked as read.",
      );
    } finally {
      setBusyIds((current) => {
        const next = new Set(current);
        next.delete(notificationId);
        return next;
      });
    }
  };

  const markAllRead = async () => {
    if (markingAll || unreadCount === 0) return;
    setMarkingAll(true);
    setError(null);
    try {
      await request<{ updated_count: number }>("/notifications/read-all", {
        method: "POST",
      });
      const readAt = new Date().toISOString();
      setNotifications((current) =>
        current.map((item) => ({ ...item, read_at: item.read_at ?? readAt })),
      );
      setUnreadCount(0);
      window.dispatchEvent(new Event("togetha:notifications-changed"));
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : "Notifications could not be marked as read.",
      );
    } finally {
      setMarkingAll(false);
    }
  };

  return (
    <div className="page-stack">
      <SectionHeading
        action={
          user ? (
            <div className="notification-actions">
              <button
                className="button button-outline button-small"
                disabled={loading}
                onClick={() => void loadNotifications()}
                type="button"
              >
                <RefreshCw size={15} />
                Refresh
              </button>
              <button
                className="button button-small"
                disabled={markingAll || unreadCount === 0}
                onClick={() => void markAllRead()}
                type="button"
              >
                <CheckCheck size={16} />
                {markingAll ? "Marking…" : "Mark all read"}
              </button>
            </div>
          ) : undefined
        }
        description="Updates about your events, invitations and reminders."
        eyebrow="Stay in the loop"
        title="Notifications"
      />

      {!ready ? (
        <div className="panel"><p className="loading-note">Checking your account…</p></div>
      ) : !user ? (
        <div className="panel">
          <EmptyState icon={<Bell size={24} />} title="Sign in to view notifications">
            <p>Updates for your Togetha account are private.</p>
          </EmptyState>
        </div>
      ) : loading && notifications.length === 0 ? (
        <div className="panel"><p className="loading-note">Loading notifications…</p></div>
      ) : error ? (
        <div className="panel notification-error-panel">
          <div className="alert alert-error" role="alert">{error}</div>
          <button className="button button-outline" onClick={() => void loadNotifications()} type="button">
            Try again
          </button>
        </div>
      ) : notifications.length === 0 ? (
        <div className="panel">
          <EmptyState icon={<Bell size={24} />} title="You’re all caught up">
            <p>New event and invitation updates will appear here.</p>
          </EmptyState>
        </div>
      ) : (
        <section className="panel notification-feed" aria-label="Notification feed">
          <div className="notification-summary">
            <span>{total} notification{total === 1 ? "" : "s"}</span>
            <strong>{unreadCount} unread</strong>
          </div>
          {notifications.map((notification) => (
            <article
              className={`notification-item${notification.read_at ? "" : " notification-unread"}`}
              key={notification.id}
            >
              <span className="notification-type-icon"><Bell size={18} /></span>
              <div className="notification-copy">
                <div className="notification-title-row">
                  <h2>{notification.title}</h2>
                  {!notification.read_at && <span className="unread-dot">Unread</span>}
                </div>
                <p>{notification.body}</p>
                <div className="notification-meta">
                  <span>{notificationIconLabel(notification.notification_type)}</span>
                  <time dateTime={notification.created_at}>
                    {formatDate(notification.created_at)}
                  </time>
                </div>
              </div>
              {!notification.read_at && (
                <button
                  className="button button-outline button-small"
                  disabled={busyIds.has(notification.id)}
                  onClick={() => void markRead(notification.id)}
                  type="button"
                >
                  {busyIds.has(notification.id) ? "Saving…" : "Mark read"}
                </button>
              )}
            </article>
          ))}
          {notifications.length < total && (
            <div className="notification-load-more">
              <button
                className="button button-outline"
                disabled={loadingMore}
                onClick={() => void loadMore()}
                type="button"
              >
                {loadingMore ? "Loading…" : "Load more"}
              </button>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
