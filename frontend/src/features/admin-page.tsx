"use client";

import {
  Activity,
  CalendarDays,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Search,
  ShieldCheck,
  Users,
  XCircle,
  type LucideIcon,
} from "lucide-react";
import { FormEvent, useEffect, useMemo, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { EmptyState, SectionHeading } from "@/components/event-ui";

type AdminOverview = {
  total_users: number;
  active_users: number;
  inactive_users: number;
  total_events: number;
  published_events: number;
  cancelled_events: number;
  total_rsvps: number;
};

type AdminUser = {
  id: string;
  email: string;
  display_name: string;
  is_active: boolean;
  role: "user" | "admin";
  created_at: string;
};

type AdminUserList = {
  items: AdminUser[];
  total: number;
  page: number;
  page_size: number;
};

const PAGE_SIZE = 10;

function formatRegistrationDate(value: string) {
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  }).format(new Date(value));
}

export function AdminPage() {
  const { user, ready, request } = useAuth();
  const [overview, setOverview] = useState<AdminOverview | null>(null);
  const [users, setUsers] = useState<AdminUserList | null>(null);
  const [overviewLoading, setOverviewLoading] = useState(true);
  const [usersLoading, setUsersLoading] = useState(true);
  const [overviewError, setOverviewError] = useState<string | null>(null);
  const [usersError, setUsersError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busyIds, setBusyIds] = useState<Set<string>>(() => new Set());
  const [reloadVersion, setReloadVersion] = useState(0);

  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [roleFilter, setRoleFilter] = useState<"all" | "user" | "admin">("all");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "inactive">("all");
  const [page, setPage] = useState(1);

  const loadOverview = async () => {
    setOverviewLoading(true);
    setOverviewError(null);
    try {
      setOverview(await request<AdminOverview>("/admin/overview"));
    } catch (cause) {
      setOverviewError(
        cause instanceof Error ? cause.message : "Could not load admin metrics.",
      );
    } finally {
      setOverviewLoading(false);
    }
  };

  useEffect(() => {
    if (!ready || user?.role !== "admin") return;
    void loadOverview();
  }, [ready, request, user?.role]);

  useEffect(() => {
    if (!ready || user?.role !== "admin") return;

    let active = true;
    setUsersLoading(true);
    setUsersError(null);

    const params = new URLSearchParams({
      page: String(page),
      page_size: String(PAGE_SIZE),
    });
    if (search) params.set("search", search);
    if (roleFilter !== "all") params.set("role", roleFilter);
    if (statusFilter !== "all") {
      params.set("is_active", String(statusFilter === "active"));
    }

    request<AdminUserList>(`/admin/users?${params.toString()}`)
      .then((result) => {
        if (!active) return;
        const lastValidPage = Math.max(1, Math.ceil(result.total / PAGE_SIZE));
        if (page > lastValidPage) {
          setPage(lastValidPage);
          return;
        }
        setUsers(result);
      })
      .catch((cause) => {
        if (active) {
          setUsersError(
            cause instanceof Error ? cause.message : "Could not load users.",
          );
        }
      })
      .finally(() => {
        if (active) setUsersLoading(false);
      });

    return () => {
      active = false;
    };
  }, [page, ready, reloadVersion, request, roleFilter, search, statusFilter, user?.role]);

  const pageCount = useMemo(
    () => Math.max(1, Math.ceil((users?.total ?? 0) / PAGE_SIZE)),
    [users?.total],
  );

  const submitSearch = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setPage(1);
    setSearch(searchInput.trim());
  };

  const runChange = async (
    target: AdminUser,
    action: "status" | "role",
    value: boolean | "user" | "admin",
  ) => {
    if (
      target.id === user?.id &&
      ((action === "status" && value === false) ||
        (action === "role" && value === "user"))
    ) {
      setActionError(
        action === "status"
          ? "You cannot deactivate your own account."
          : "You cannot demote your own account.",
      );
      return;
    }

    const confirmation =
      action === "status"
        ? `${value ? "Activate" : "Deactivate"} ${target.display_name}?`
        : `${value === "admin" ? "Promote" : "Demote"} ${target.display_name} ${
            value === "admin" ? "to administrator" : "to standard user"
          }?`;
    if (!window.confirm(confirmation)) return;

    setBusyIds((current) => new Set(current).add(target.id));
    setActionError(null);
    setSuccess(null);
    try {
      const body =
        action === "status" ? { is_active: value } : { role: value };
      await request<AdminUser>(`/admin/users/${target.id}/${action}`, {
        method: "PATCH",
        body: JSON.stringify(body),
      });
      setSuccess(
        action === "status"
          ? `${target.display_name} was ${value ? "activated" : "deactivated"}.`
          : `${target.display_name}'s role was updated.`,
      );
      void loadOverview();
      setReloadVersion((current) => current + 1);
    } catch (cause) {
      setActionError(
        cause instanceof Error ? cause.message : "The user could not be updated.",
      );
    } finally {
      setBusyIds((current) => {
        const next = new Set(current);
        next.delete(target.id);
        return next;
      });
    }
  };

  if (!ready) {
    return (
      <div className="page-stack">
        <SectionHeading eyebrow="Administration" title="Admin dashboard" />
        <div className="panel"><p className="loading-note">Checking your account…</p></div>
      </div>
    );
  }

  if (user?.role !== "admin") {
    return (
      <div className="page-stack">
        <SectionHeading eyebrow="Administration" title="Admin dashboard" />
        <div className="panel">
          <EmptyState icon={<ShieldCheck size={24} />} title="Administrator access required">
            <p>You do not have permission to view this page.</p>
          </EmptyState>
        </div>
      </div>
    );
  }

  const overviewCards: Array<[string, number, LucideIcon]> = overview
    ? [
        ["Total users", overview.total_users, Users],
        ["Active users", overview.active_users, CheckCircle2],
        ["Inactive users", overview.inactive_users, XCircle],
        ["Total events", overview.total_events, CalendarDays],
        ["Published events", overview.published_events, CheckCircle2],
        ["Cancelled events", overview.cancelled_events, XCircle],
        ["Total RSVPs", overview.total_rsvps, Activity],
      ]
    : [];

  return (
    <div className="page-stack">
      <SectionHeading
        eyebrow="Administration"
        title="Admin dashboard"
        description="Monitor Togetha activity and manage user accounts."
      />

      {overviewError && <div className="alert alert-error" role="alert">{overviewError}</div>}
      {actionError && <div className="alert alert-error" role="alert">{actionError}</div>}
      {success && <div className="alert alert-success" role="status">{success}</div>}

      {overviewLoading ? (
        <div className="panel"><p className="loading-note">Loading overview…</p></div>
      ) : (
        <section className="admin-overview" aria-label="Admin overview">
          {overviewCards.map(([label, value, Icon]) => (
            <article className="panel admin-metric" key={String(label)}>
              <span className="admin-metric-icon"><Icon size={18} /></span>
              <div>
                <strong>{value}</strong>
                <span>{label}</span>
              </div>
            </article>
          ))}
        </section>
      )}

      <section className="panel admin-users-panel">
        <div className="admin-users-heading">
          <div>
            <h2>Users</h2>
            <p>Search and manage registered accounts.</p>
          </div>
          {users && <span className="muted-copy">{users.total} registered</span>}
        </div>

        <form className="admin-filter-row" onSubmit={submitSearch}>
          <label className="admin-search">
            <Search size={16} />
            <input
              aria-label="Search users"
              value={searchInput}
              onChange={(event) => setSearchInput(event.target.value)}
              placeholder="Search name or email"
            />
          </label>
          <select
            aria-label="Filter by role"
            className="form-select"
            value={roleFilter}
            onChange={(event) => {
              setPage(1);
              setRoleFilter(event.target.value as "all" | "user" | "admin");
            }}
          >
            <option value="all">All roles</option>
            <option value="user">User</option>
            <option value="admin">Admin</option>
          </select>
          <select
            aria-label="Filter by account status"
            className="form-select"
            value={statusFilter}
            onChange={(event) => {
              setPage(1);
              setStatusFilter(event.target.value as "all" | "active" | "inactive");
            }}
          >
            <option value="all">All statuses</option>
            <option value="active">Active</option>
            <option value="inactive">Inactive</option>
          </select>
          <button className="button button-small" type="submit">Search</button>
        </form>

        {usersError && <div className="alert alert-error" role="alert">{usersError}</div>}
        {usersLoading || users?.page !== page ? (
          <p className="loading-note">Loading users…</p>
        ) : users?.items.length ? (
          <>
            <div className="admin-table-wrap">
              <table className="admin-table">
                <thead>
                  <tr>
                    <th>User</th>
                    <th>Role</th>
                    <th>Status</th>
                    <th>Registered</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {users.items.map((target) => {
                    const isSelf = target.id === user.id;
                    const busy = busyIds.has(target.id);
                    return (
                      <tr key={target.id}>
                        <td>
                          <div className="admin-user-cell">
                            <span className="avatar avatar-small">
                              {target.display_name.slice(0, 1).toUpperCase()}
                            </span>
                            <div>
                              <strong>{target.display_name}</strong>
                              <span>{target.email}</span>
                            </div>
                          </div>
                        </td>
                        <td>
                          <select
                            aria-label={`Role for ${target.display_name}`}
                            className="form-select admin-inline-select"
                            disabled={busy || isSelf}
                            value={target.role}
                            onChange={(event) =>
                              void runChange(
                                target,
                                "role",
                                event.target.value as "user" | "admin",
                              )
                            }
                          >
                            <option value="user">User</option>
                            <option value="admin">Admin</option>
                          </select>
                        </td>
                        <td>
                          <span className={`status-pill ${target.is_active ? "status-published" : "status-cancelled"}`}>
                            {target.is_active ? "Active" : "Inactive"}
                          </span>
                        </td>
                        <td>{formatRegistrationDate(target.created_at)}</td>
                        <td>
                          <button
                            className="button button-small button-outline"
                            disabled={busy || isSelf}
                            onClick={() =>
                              void runChange(target, "status", !target.is_active)
                            }
                            type="button"
                          >
                            {target.is_active ? "Deactivate" : "Activate"}
                          </button>
                          {isSelf && <small className="admin-self-note">Your account</small>}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <div className="admin-pagination">
              <span>Page {page} of {pageCount}</span>
              <div>
                <button
                  className="icon-button"
                  aria-label="Previous page"
                  disabled={page <= 1 || usersLoading}
                  onClick={() => setPage((current) => Math.max(1, current - 1))}
                  type="button"
                >
                  <ChevronLeft size={18} />
                </button>
                <button
                  className="icon-button"
                  aria-label="Next page"
                  disabled={page >= pageCount || usersLoading}
                  onClick={() => setPage((current) => current + 1)}
                  type="button"
                >
                  <ChevronRight size={18} />
                </button>
              </div>
            </div>
          </>
        ) : (
          <EmptyState icon={<Users size={24} />} title="No users found">
            <p>Try changing the search or filters.</p>
          </EmptyState>
        )}
      </section>
    </div>
  );
}
