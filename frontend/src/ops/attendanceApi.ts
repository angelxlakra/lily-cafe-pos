// Staff, attendance marking, advances and payslips (backend: /staff).

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import apiClient from '../api/client';

export type Status = 'present' | 'absent' | 'double' | 'one_half' | 'half' | 'leave' | 'off';
export type PayType = 'monthly' | 'daily' | 'hourly';

export const ADMIN_STATUSES: Status[] = ['present', 'absent'];
export const OWNER_STATUSES: Status[] = ['present', 'absent', 'double', 'one_half', 'half', 'leave', 'off'];

export const STATUS_WORDS: Record<Status, string> = {
  present: 'Present (P)',
  absent: 'Absent (A)',
  double: 'P + P (2×)',
  one_half: 'P + 1/2 (1.5×)',
  half: 'Half day (½)',
  leave: 'Paid Leave (PL)',
  off: 'Weekly Off',
};

export const STATUS_SHORT: Record<Status, string> = {
  present: 'P',
  absent: 'A',
  double: 'P+P',
  one_half: 'P+½',
  half: '½',
  leave: 'PL',
  off: 'Off',
};

/** The round status button: green came in, red absent, amber half day, blue paid leave, grey off. */
const STATUS_TONE: Record<Status, string> = {
  present: 'is-green', double: 'is-green', one_half: 'is-green',
  absent: 'is-red', half: 'is-amber', leave: 'is-blue', off: 'is-grey',
};
export const markClass = (s: Status, on = false) => `att-mark ${STATUS_TONE[s]}${on ? ' on' : ''}`;

export const PAY_TYPE_LABELS: Record<PayType, string> = {
  monthly: 'Monthly',
  daily: 'Per day',
  hourly: 'Per hour',
};

export interface Staff {
  id: number;
  name: string;
  phone: string | null;
  monthly_salary: string;
  pay_type: PayType;
  hours_per_day: string;
  overtime_rate: string;
  joined_on: string;
  /** Last working day; null while they still work here. */
  left_on: string | null;
}
export type StaffIn = Omit<Staff, 'id'>;

/** Weekdays are stored Monday = 0 … Sunday = 6. */
export const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

export interface StaffSettings {
  weekly_offs: number[];
  weekly_off_paid: boolean;
  paid_leaves_per_month: string;
  carry_over: boolean;
}

export interface MarkRow {
  staff_id: number;
  name: string;
  status: Status | null;
  overtime_hours: string;
  locked: boolean;
}
export interface MarkDay { day: string; weekly_off: boolean; rows: MarkRow[] }

export interface Payslip {
  staff_id: number;
  name: string;
  month: string;
  paid_on: string | null;
  paid_by: string | null;
  joined_on: string;
  left_on: string | null;
  days_in_month: number;
  pay_type?: PayType;
  hours_per_day?: string;
  salary: string;
  day_rate: string;
  hourly_rate?: string;
  counts: Record<'present' | 'double' | 'one_half' | 'half' | 'absent' | 'leave_paid' | 'leave_unpaid' | 'off_paid' | 'off_unpaid' | 'unmarked', string>;
  paid_days: string;
  leave_allowance: string;
  leave_used: string;
  leave_carry_out: string;
  gross: string;
  /** Missing on payslips frozen before OT became days (they have overtime_hours instead). */
  overtime_days?: number;
  overtime_hours?: string;
  /** OT rupees: typed by the owner (hours × rate on old frozen payslips). */
  overtime: string;
  repayment: string;
  net: number;
  advance_before: string;
  advance_after: string;
}

export interface Advance { id: number; day: string; amount: string; note: string | null; recorded_by: string }
export interface Advances { advances: Advance[]; balance: string }

export interface StaffMonthDay {
  day: string;
  weekday: number;
  weekly_off: boolean;
  status: Status | null;
  overtime_hours: string;
  editable: boolean;
  advances: Advance[];
}

export interface StaffMonth {
  staff_id: number;
  name: string;
  phone: string | null;
  pay_type: PayType | null;
  monthly_salary: string | null;
  joined_on: string;
  left_on: string | null;
  month: string;
  locked: boolean;
  paid_on: string | null;
  totals: {
    present: number;
    absent: number;
    double: number;
    one_half: number;
    half: number;
    leave: number;
    off: number;
    overtime_days: number;
    advance_total: string;
  };
  days: StaffMonthDay[];
}

const keys = {
  staff: ['staff'] as const,
  settings: ['staff', 'settings'] as const,
  day: (day: string) => ['staff', 'attendance', day] as const,
  month: (id: number, month: string) => ['staff', 'month', id, month] as const,
  pay: (month: string) => ['staff', 'pay', month] as const,
  advances: (id: number) => ['staff', 'advances', id] as const,
};

const get = async <T,>(url: string, params?: object) => (await apiClient.get<T>(url, { params })).data;

export const useStaff = () => useQuery({ queryKey: keys.staff, queryFn: () => get<Staff[]>('/staff') });
export const useStaffSettings = () => useQuery({ queryKey: keys.settings, queryFn: () => get<StaffSettings>('/staff/settings') });
export const useMarkDay = (day: string) => useQuery({ queryKey: keys.day(day), queryFn: () => get<MarkDay>('/staff/attendance', { day }) });
export const useStaffMonth = (id: number, month: string) =>
  useQuery({ queryKey: keys.month(id, month), queryFn: () => get<StaffMonth>(`/staff/${id}/month`, { month }), enabled: !!id && !!month });
export const usePay = (month: string) => useQuery({ queryKey: keys.pay(month), queryFn: () => get<Payslip[]>('/staff/pay', { month }) });
export const useAdvances = (id: number) => useQuery({ queryKey: keys.advances(id), queryFn: () => get<Advances>(`/staff/${id}/advances`) });

/** Every staff change can move pay figures, so refresh everything under /staff. */
function useStaffMutation<A, R>(fn: (args: A) => Promise<R>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: fn, onSuccess: () => qc.invalidateQueries({ queryKey: ['staff'] }) });
}

export const useSaveStaff = () => useStaffMutation(({ id, ...data }: Partial<StaffIn> & { id?: number }) =>
  id ? apiClient.patch(`/staff/${id}`, data) : apiClient.post('/staff', data));
export const useSaveSettings = () => useStaffMutation((data: StaffSettings) => apiClient.put('/staff/settings', data));
export const useSaveDay = () => useStaffMutation((data: { day: string; rows: { staff_id: number; status: Status | null; overtime_hours: string }[] }) =>
  apiClient.put<MarkDay>('/staff/attendance', data).then(r => r.data));
export const useSetPayslip = () => useStaffMutation(({ id, month, ...data }: { id: number; month: string; repayment?: string; overtime_pay?: string }) =>
  apiClient.put(`/staff/${id}/payslip`, data, { params: { month } }));
export const useMarkPaid = () => useStaffMutation(({ id, month, paid_on }: { id: number; month: string; paid_on: string | null }) =>
  paid_on
    ? apiClient.post(`/staff/${id}/payslip/paid`, { paid_on }, { params: { month } })
    : apiClient.delete(`/staff/${id}/payslip/paid`, { params: { month } }));
export const useAddAdvance = () => useStaffMutation(({ id, ...data }: { id: number; day: string; amount: string; note: string }) =>
  apiClient.post(`/staff/${id}/advances`, data));
export const useEditAdvance = () => useStaffMutation(({ id, advanceId, ...data }: { id: number; advanceId: number; amount?: string; note?: string }) =>
  apiClient.patch(`/staff/${id}/advances/${advanceId}`, data));
export const useDeleteAdvance = () => useStaffMutation(({ id, advanceId }: { id: number; advanceId: number }) =>
  apiClient.delete(`/staff/${id}/advances/${advanceId}`));
