import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import apiClient from '../api/client';
import { inventoryKeys } from '../hooks/useInventory';
import { costingKeys } from '../hooks/useCosting';

export type MarketRunLineStatus = 'planned' | 'dropped_mk' | 'delivered_lily' | 'priced' | 'skipped';

export interface MarketRunLine {
  id: number;
  run_id: number;
  item_id: number;
  name: string;
  unit: string;
  brand: string | null;
  vendor_name: string | null;
  planned_marys_qty: number | string;
  planned_lily_qty: number | string;
  planned_total_qty: number | string;
  actual_bought_qty: number | string | null;
  actual_marys_qty: number | string | null;
  actual_lily_qty: number | string | null;
  status: MarketRunLineStatus;
  is_fixed_price: boolean;
  unit_price: number | string | null;
  suggested_unit_price: number | string | null;
  total_amount: number | string | null;
  transfer_id: number | null;
  transfer_status: 'sent' | 'received' | 'adjusted' | null;
  transfer_received_qty: number | string | null;
  purchase_tx_id: number | null;
  note: string | null;
  dropped_by: string | null;
  dropped_at: string | null;
  delivered_by: string | null;
  delivered_at: string | null;
  priced_by: string | null;
  priced_at: string | null;
}

export interface MarketRun {
  id: number;
  run_date: string;
  status: 'planned' | 'in_progress' | 'completed';
  note: string | null;
  created_by: string;
  created_at: string;
  completed_at: string | null;
  lines: MarketRunLine[];
}

export interface MarketRunResponse {
  run_date: string;
  today: string;
  tomorrow: string;
  run: MarketRun | null;
}

export interface PlanLinePayload {
  item_id: number;
  planned_marys_qty: number;
  planned_lily_qty: number;
  is_fixed_price?: boolean;
  note?: string | null;
}

export const marketRunKeys = {
  all: ['market-runs'] as const,
  day: (date?: string) => ['market-runs', 'current', date ?? 'today'] as const,
};

/** Chicken has a known rate, so its price is filled in on the daily sheet. */
export const isFixedPrice = (name: string) => name.toLowerCase().includes('chicken');

const CACHE_KEY = 'lily_market_run_cache_v1';

function saveCache(date: string, data: MarketRunResponse) {
  try {
    localStorage.setItem(`${CACHE_KEY}:${date}`, JSON.stringify(data));
  } catch {
    // Private mode or full storage: skip offline cache silently.
  }
}

function loadCache(date?: string): MarketRunResponse | undefined {
  if (!date) return undefined;
  try {
    const raw = localStorage.getItem(`${CACHE_KEY}:${date}`);
    return raw ? (JSON.parse(raw) as MarketRunResponse) : undefined;
  } catch {
    return undefined;
  }
}

export function useMarketRun(runDate?: string) {
  return useQuery({
    queryKey: marketRunKeys.day(runDate),
    queryFn: async () => {
      const { data } = await apiClient.get<MarketRunResponse>('/market-runs/current', {
        params: runDate ? { run_date: runDate } : undefined,
      });
      saveCache(data.run_date, data);
      return data;
    },
    placeholderData: () => loadCache(runDate),
  });
}

function useInvalidateRuns() {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: marketRunKeys.all });
    qc.invalidateQueries({ queryKey: ['transfers'] });
    qc.invalidateQueries({ queryKey: inventoryKeys.all });
    qc.invalidateQueries({ queryKey: costingKeys.all });
  };
}

export function useSaveMarketRunPlan() {
  const invalidate = useInvalidateRuns();
  return useMutation({
    mutationFn: ({ runDate, note, lines }: { runDate: string; note?: string | null; lines: PlanLinePayload[] }) =>
      apiClient.put<MarketRun>(`/market-runs/${runDate}`, { note: note ?? null, lines }).then(r => r.data),
    onSuccess: invalidate,
  });
}

/** Change only the items sent (0 + 0 takes one off); the rest of that day's run is left alone. */
export function useMergeMarketRunPlan() {
  const qc = useQueryClient();
  const invalidate = useInvalidateRuns();
  return useMutation({
    mutationFn: ({ runDate, lines }: { runDate: string; lines: PlanLinePayload[] }) =>
      apiClient.patch<MarketRun | null>(`/market-runs/${runDate}`, { lines }).then(r => r.data),
    onSuccess: (run, { runDate }) => {
      qc.setQueryData<MarketRunResponse>(marketRunKeys.day(runDate), old => old && { ...old, run });
      invalidate();
    },
  });
}

export function useAddMarketRunLine() {
  const invalidate = useInvalidateRuns();
  return useMutation({
    mutationFn: ({ runId, line }: { runId: number; line: PlanLinePayload }) =>
      apiClient.post<MarketRun>(`/market-runs/${runId}/lines`, line).then(r => r.data),
    onSuccess: invalidate,
  });
}

export function useDropAtMarys() {
  const invalidate = useInvalidateRuns();
  return useMutation({
    mutationFn: ({ lineId, actual_bought_qty, actual_marys_qty, note }: {
      lineId: number;
      actual_bought_qty?: number;
      actual_marys_qty: number;
      note?: string;
    }) =>
      apiClient.patch<MarketRun>(`/market-runs/lines/${lineId}/drop-marys`, {
        actual_bought_qty,
        actual_marys_qty,
        note,
      }).then(r => r.data),
    onSuccess: invalidate,
  });
}

export function useDeliverToLily() {
  const invalidate = useInvalidateRuns();
  return useMutation({
    mutationFn: ({ lineId, actual_bought_qty, actual_lily_qty, note }: {
      lineId: number;
      actual_bought_qty?: number;
      actual_lily_qty?: number;
      note?: string;
    }) =>
      apiClient.patch<MarketRun>(`/market-runs/lines/${lineId}/deliver-lily`, {
        actual_bought_qty,
        actual_lily_qty,
        note,
      }).then(r => r.data),
    onSuccess: invalidate,
  });
}

export function usePriceRunLine() {
  const invalidate = useInvalidateRuns();
  return useMutation({
    mutationFn: ({ lineId, total_amount, vendor_name, note }: {
      lineId: number;
      total_amount: number;
      vendor_name?: string;
      note?: string;
    }) =>
      apiClient.post<MarketRun>(`/market-runs/lines/${lineId}/price`, {
        total_amount,
        vendor_name,
        note,
      }).then(r => r.data),
    onSuccess: invalidate,
  });
}
