// ========================================
// Ask API Client — natural-language questions and taps answered by a page of blocks
// ========================================

import { asAnswer } from '../components/ask/answer';
import apiClient from './client';

export type PeriodOut =
  | { kind: 'named'; name: string }
  | { kind: 'month'; year: number; month: number }
  | { kind: 'range'; start: string; end: string }
  | { kind: 'since'; start: string }
  | { kind: 'day'; date: string };

export type Measure = 'sales' | 'orders' | 'quantity' | 'average_order';

export interface Scope {
  kind: 'all' | 'food' | 'beverages' | 'category' | 'dish';
  name: string | null;
}

export interface Side {
  scope: Scope;
  period: PeriodOut | null;
}

/** One part of a plan. The server wants every field, with the unused ones null. */
export interface PlanBlock {
  type: 'report' | 'trend' | 'compare' | 'ranking' | 'what_changed';
  report: string | null;
  dish: string | null;
  limit: number | null;
  measure: Measure | null;
  measures: Measure[] | null;
  scope: Scope | null;
  period: PeriodOut | null;
  compare_to: PeriodOut | { kind: 'previous' } | null;
  side_a: Side | null;
  side_b: Side | null;
  by: 'dish' | 'category' | null;
  order: 'top' | 'bottom' | 'rising' | 'falling' | null;
}

/** What an answer was made from. Sent back to follow it up, open it or change it. */
export interface Plan {
  action: 'answer' | 'clarify' | 'unsupported';
  blocks: PlanBlock[];
  message: string | null;
  closest: PlanBlock[];
}

export interface Tap {
  label: string;
  plan: Plan;
}

/** What can be changed in place. Null means that control isn't shown. */
export interface Controls {
  period: string | null;
  scope: Scope | null;
  sides: [Scope, Scope] | null;
  measure: 'sales' | 'quantity' | null;
  compare_to: 'previous' | 'four_weeks' | null;
  order: 'top' | 'rising' | 'falling' | null;
}

/** Exactly one of these. */
export type Change =
  | { period: PeriodOut }
  | { scope: Scope }
  | { side_a: Scope }
  | { side_b: Scope }
  | { measure: 'sales' | 'quantity' }
  | { compare_to: 'previous' | 'four_weeks' }
  | { order: 'top' | 'rising' | 'falling' };

export type Unit = 'rupees' | 'count';

export interface TrendPoint {
  date: string | null;
  label: string;
  /** Null when this side has no such day, which is not the same as no sales. */
  value: number | null;
  previous: number | null;
  previous_date: string | null;
  tap: Tap | null;
}

type Sum = { orders: number; average_order: number; sales: number };

export interface TrendData {
  measure: Measure;
  unit: Unit;
  basis: string | null;
  bucket: 'part' | 'day' | 'week' | 'month';
  summary: string;
  points: TrendPoint[];
  total: number;
  previous_total: number | null;
  change_pct: number | null;
  adds_up: { now: Sum; before: Sum } | null;
  notes: string[];
}

export interface CompareRow {
  measure: Measure;
  unit: Unit;
  a: number;
  b: number;
  change: number;
  change_pct: number | null;
}

export interface CompareData {
  sides: [string, string];
  basis: string | null;
  rows: CompareRow[];
  per_day: CompareRow[] | null;
  notes: string[];
}

export interface RankingRow {
  name: string;
  quantity: number;
  sales: number;
  orders: number;
  previous_quantity: number | null;
  previous_sales: number | null;
  tap: Tap;
}

export interface RankingData {
  by: 'dish' | 'category';
  order: 'top' | 'bottom' | 'rising' | 'falling';
  basis: string;
  rows: RankingRow[];
  notes: string[];
}

export interface ChangeLine {
  kind: 'orders' | 'weekday' | 'dish' | 'category' | 'time' | 'parcel' | 'cancelled';
  text: string;
  /** Null for a line that is only a sentence. */
  change_rupees: number | null;
  tap: Tap | null;
}

export interface WhatChangedData {
  verdict: 'changed' | 'spread' | 'flat' | 'no_earlier' | 'no_sales' | 'uneven';
  /** Said when there is nothing to list. */
  sentence: string | null;
  lines: ChangeLine[];
  notes: string[];
  basis: string;
}

interface BlockFrame {
  title: string;
  period_label: string | null;
  compare_label: string | null;
  report_id: string | null;
  dish: string | null;
  /** One sentence written by the backend, when this block is the whole answer. */
  caption: string | null;
  error: string | null;
}

export type AnswerBlock = BlockFrame &
  (
    | { type: 'trend'; data: TrendData | null }
    | { type: 'compare'; data: CompareData | null }
    | { type: 'ranking'; data: RankingData | null }
    | { type: 'what_changed'; data: WhatChangedData | null }
    | { type: 'report'; data: Record<string, unknown> | null }
  );

export interface AskResponse {
  kind: 'answer' | 'clarify' | 'unsupported';
  title: string | null;
  headline: string | null;
  controls: Controls | null;
  blocks: AnswerBlock[] | null;
  plan: Plan | null;
  message: string | null;
  candidates: string[];
  suggestions: Tap[];
}

export type AskRequest =
  | { question: string; previous: Plan | null; previous_question: string | null; blocks: true }
  | { plan: Plan; change?: Change; blocks: true };

export async function askQuestion(request: AskRequest): Promise<AskResponse> {
  // A typed question waits for the model, which can outlast the usual 10 seconds.
  const response = await apiClient.post<AskResponse>('/ask', request, 'question' in request ? { timeout: 30000 } : undefined);
  return asAnswer(response.data);
}

// ========================================
// Morning digest — computed in code, no model involved
// ========================================

export interface DigestLine {
  /** 'revenue' | 'top_item' | 'cash' | 'stock' | 'month' */
  kind: string;
  text: string;
  numbers: Record<string, unknown>;
}

export interface DigestFlag {
  rule: string;
  severity: 'info' | 'warn';
  sentence: string;
  numbers: Record<string, unknown>;
}

export interface Digest {
  /** The IST calendar day the digest is about. */
  date: string;
  lines: DigestLine[];
  flags: DigestFlag[];
  email_sent_at: string | null;
}

export async function fetchDigest(): Promise<Digest | null> {
  const response = await apiClient.get<{ digest: Digest | null }>('/ask/digest');
  return response.data.digest;
}
