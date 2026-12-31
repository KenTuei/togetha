export type UserRole = "user" | "admin";

export type User = {
  id: string;
  email: string;
  display_name: string;
  is_active: boolean;
  role: UserRole;
};

export type EventRecord = {
  id: string;
  title: string;
  description: string | null;
  status: "draft" | "published" | "cancelled";
  visibility: "private" | "link_only";
  starts_at: string;
  ends_at: string;
  timezone: string;
  all_day: boolean;
  capacity: number | null;
  location_name: string | null;
  location_address: string | null;
  published_at: string | null;
  cancelled_at: string | null;
  created_at: string;
  updated_at: string;
};

export type TokenResponse = {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
};

export type RSVPChoice = "going" | "maybe" | "declined";

export type EventRSVP = {
  id: string;
  event_id: string;
  status: "going" | "maybe" | "cant_make_it";
  guest_name: string | null;
  guest_email: string | null;
  registered_user_id: string | null;
  registered_user_display_name: string | null;
  responded_at: string;
  created_at: string;
  updated_at: string;
};

export type NotificationType =
  | "invitation"
  | "rsvp_update"
  | "event_update"
  | "event_cancelled"
  | "reminder";

export type NotificationRecord = {
  id: string;
  event_id: string | null;
  notification_type: NotificationType;
  title: string;
  body: string;
  read_at: string | null;
  created_at: string;
};

export type NotificationPage = {
  items: NotificationRecord[];
  offset: number;
  limit: number;
  total: number;
};

export type UnreadNotificationCount = {
  count: number;
};

export type EventReminderRecord = {
  id: string;
  event_id: string;
  remind_at: string;
  sent_at: string | null;
  cancelled_at: string | null;
  created_at: string;
};

export type PersonalReminderRecord = {
  id: string;
  event_id: string;
  remind_at: string;
  sent_at: string | null;
  cancelled_at: string | null;
  created_at: string;
};
