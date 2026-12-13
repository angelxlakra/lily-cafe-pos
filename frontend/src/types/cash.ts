export interface DailyCashCounter {
  id: number;
  date: string;
  opening_balance: number;
  closing_balance: number | null;
  expected_closing: number | null;
  variance: number | null;
  notes: string | null;
  opened_by: string;
  closed_by: string | null;
  verified_by: string | null;
  opened_at: string;
  closed_at: string | null;
  verified_at: string | null;
  is_verified: boolean;
  status: 'open' | 'closed_pending_verification' | 'verified';
  // v0.2 Patch - Denomination counts
  opening_500s: number;
  opening_200s: number;
  opening_100s: number;
  opening_50s: number;
  opening_20s: number;
  opening_10s: number;
  opening_coin_20s: number;
  opening_coin_10s: number;
  opening_5s: number;
  opening_2s: number;
  opening_1s: number;
  closing_500s: number | null;
  closing_200s: number | null;
  closing_100s: number | null;
  closing_50s: number | null;
  closing_20s: number | null;
  closing_10s: number | null;
  closing_coin_20s: number | null;
  closing_coin_10s: number | null;
  closing_5s: number | null;
  closing_2s: number | null;
  closing_1s: number | null;
}

export interface CashCounterOpen {
  date?: string; // YYYY-MM-DD; left out, the server opens its own business day
  // v0.2 Patch - Denomination counting replaces single balance
  opening_500s: number;
  opening_200s: number;
  opening_100s: number;
  opening_50s: number;
  opening_20s: number;
  opening_10s: number;
  opening_coin_20s: number;
  opening_coin_10s: number;
  opening_5s: number;
  opening_2s: number;
  opening_1s: number;
  notes?: string;
}

export interface CashCounterClose {
  date: string; // ISO date format (YYYY-MM-DD)
  // v0.2 Patch - Denomination counting replaces single balance
  closing_500s: number;
  closing_200s: number;
  closing_100s: number;
  closing_50s: number;
  closing_20s: number;
  closing_10s: number;
  closing_coin_20s: number;
  closing_coin_10s: number;
  closing_5s: number;
  closing_2s: number;
  closing_1s: number;
  notes?: string;
}

export interface CashCounterVerify {
  owner_password: string;
  notes?: string;
}

export interface CashCounterReopen {
  owner_password?: string;
}

// Decimal fields arrive from the API as strings (e.g. "750.50").
export interface CashCounterDayResponse {
  date: string;
  counter: (DailyCashCounter & { cash_payments_total: string | null }) | null;
  cash_payments_total: string;
  cash_payments_count: number;
  prev_date: string | null;
  next_date: string | null;
}

export interface CashCounterHistoryResponse {
  history: DailyCashCounter[];
  total: number;
  limit: number;
  offset: number;
}
