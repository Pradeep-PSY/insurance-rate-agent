export interface User {
  id: string;
  name: string;
  email: string;
}

export interface Citation {
  file?: string;
  sheet?: string;
  range?: string;
  page?: number;
  table?: string;
  row?: string | number;
  column?: string;
  [key: string]: unknown;
}

export interface ConditionalRate {
  if?: Record<string, unknown>;
  percent: number;
  cites?: Citation[];
  notes?: string[];
}

export interface RateComponent {
  applicability?: "applicable" | "not_applicable" | "not_published" | string;
  status?: "resolved" | "ambiguous" | "unsupported" | string;
  reason?: string | null;
  percent?: number;
  cites?: Citation[];
  depends_on?: string[];
  collapsed_unknowns?: string[];
  conditional_rates?: ConditionalRate[];
}

export interface Result {
  status: "resolved" | "ambiguous" | "unsupported" | "failed" | "processing" | string;
  reason?: string | null;
  missing_facts?: string[];
  rates?: {
    od?: RateComponent;
    tp?: RateComponent;
  };
  citations?: Citation[];
  confidence?: { level?: string; reason?: string };
  warnings?: string[];
  trace?: string[];
  facts?: Record<string, unknown>;
  grid?: { file?: string; sha256?: string };
}

export interface Evidence {
  page?: number;
  text?: string;
}

export interface Analysis {
  id: string;
  filename: string;
  created_at: string;
  updated_at?: string;
  status: string;
  insurer?: string | null;
  facts?: Record<string, unknown> | null;
  evidence?: Record<string, Evidence> | null;
  flags?: string[] | null;
  result?: Result | null;
  error?: string | null;
  pdf_sha256?: string;
  summary_rates?: { od?: RateComponent; tp?: RateComponent } | null;
}
