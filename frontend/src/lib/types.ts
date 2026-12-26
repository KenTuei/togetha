export type User = {
  id: string;
  email: string;
  display_name: string;
  is_active: boolean;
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
