// Recipe chat: type a recipe, check the draft the server settles, save it through /costing.
import apiClient from '../api/client';

export interface Candidate { id: number; name: string; brand: string | null; unit: string | null }

export interface ChatLine {
  key: string;
  heard: string;
  name_as_said: string;
  brand_as_said: string | null;
  item_id: number | null;
  alternatives: number[];
  quantity: number | null;
  unit: string | null;
  locked: boolean;
  confirmed: boolean;
  // Worked out by the server:
  item_name: string | null;
  item_unit: string | null;
  status: 'ok' | 'check' | 'ask';
  candidates: Candidate[];
  question: string | null;
  note: string | null;
  not_costed: boolean;
}

export interface ChatSubject {
  kind: 'dish' | 'made' | 'unknown';
  name: string | null;
  menu_item_id: number | null;
  item_id: number | null;
  locked: boolean;
  status: 'ok' | 'ask';
  candidates: Candidate[];
  can_create: boolean;
  existing_costing_id: number | null;
  question: string | null;
}

export interface ChatDraft {
  /** One recipe card. */
  key: string;
  /** Set by the page once this card was saved. */
  saved: boolean;
  /** Set by the page when the card was continued on the recipe page. */
  handed_off: boolean;
  subject: ChatSubject;
  batch_makes: number | null;
  batch_locked: boolean;
  lines: ChatLine[];
  ignored: string[];
  batch_question: string | null;
  questions: string[];
  ready: boolean;
}

export type KindHint = 'dish' | 'made';

export interface TurnResult {
  /** The cards this message touched: the open one if changed, plus new ones. */
  drafts: ChatDraft[];
  focus_key: string | null;
  message: string | null;
}

/** `todo`: the names of the recipes still to do (older servers leave it out). */
export interface SessionSummary { id: string; version: number; updated_at: string | null; recipes: string[]; left: number; todo?: string[] }
export interface SessionState { cards: ChatDraft[]; activeKey: string | null; hint: KindHint | null; saved: Record<string, { path: string; name: string }> }
export interface SessionOut { id: string; version: number; status: string; state: SessionState }

export const recipeChatApi = {
  sessions: async (): Promise<SessionSummary[]> => (await apiClient.get<SessionSummary[]>('/recipe-chat/sessions')).data,
  session: async (id: string): Promise<SessionOut> => (await apiClient.get<SessionOut>(`/recipe-chat/sessions/${id}`)).data,
  /** Create (no base version) or update. A 409 means another device saved first. */
  saveSession: async (id: string, state: SessionState, baseVersion: number | null): Promise<{ version: number; status: string }> =>
    (await apiClient.put<{ version: number; status: string }>(`/recipe-chat/sessions/${id}`, { state, base_version: baseVersion })).data,
  deleteSession: async (id: string): Promise<void> => { await apiClient.delete(`/recipe-chat/sessions/${id}`); },

  /** Empty text only re-checks the open card: no model call. */
  turn: async (body: { text: string; kind_hint: KindHint | null; active: ChatDraft | null }, signal?: AbortSignal): Promise<TurnResult> =>
    (await apiClient.post<TurnResult>('/recipe-chat/turn', body, { signal })).data,
};
