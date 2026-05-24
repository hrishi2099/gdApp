export type Role = "admin" | "analyst" | "viewer";
export type EventStatus = "new" | "reviewed" | "dismissed";

export interface User {
  id: string;
  organization_id: string;
  email: string;
  full_name: string;
  role: Role;
  is_active: boolean;
  created_at: string;
}

export interface Tokens {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export interface Plot {
  id: string;
  organization_id: string;
  name: string;
  description: string;
  geometry: GeoJSON.Polygon | null;
  monitoring_enabled: boolean;
  baseline_date: string | null;
  last_checked_at: string | null;
  created_at: string;
  area_m2: number;
}

export interface ChangeEvent {
  id: string;
  plot_id: string;
  organization_id: string;
  status: EventStatus;
  change_score: number;
  area_changed_m2: number;
  detected_at: string;
  baseline_scene_date: string | null;
  current_scene_date: string | null;
  geometry: GeoJSON.MultiPolygon | null;
  before_thumb_url: string | null;
  after_thumb_url: string | null;
  diff_thumb_url: string | null;
  reviewed_at: string | null;
}
