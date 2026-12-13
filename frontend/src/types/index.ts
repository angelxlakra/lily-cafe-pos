// ========================================
// TypeScript Type Definitions
// Lily Cafe POS System - Frontend
// ========================================

// ========================================
// Authentication Types
// ========================================

export type UserRole = 'owner' | 'admin';

export interface User {
  username: string;
  role: UserRole;
  /** The login's own branch: "mk" is Mary's Kitchen. */
  branch?: 'lily' | 'mk';
  authenticated: boolean;
}

export interface LoginRequest {
  username: string;
  password: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
}

// ========================================
// Menu Item Types
// ========================================

export interface MenuItem {
  id: number;
  name: string;
  description: string | null;
  price: number; // Price in paise
  category_id: number;
  category: Category;
  is_vegetarian: boolean;
  is_beverage: boolean; // true = bar item, false = kitchen item
  is_available: boolean;
  created_at: string;
  updated_at: string;
}

export interface CreateMenuItemRequest {
  name: string;
  description?: string | null;
  price: number; // Price in paise
  category_id: number;
  is_vegetarian?: boolean;
  is_beverage?: boolean;
}

export interface UpdateMenuItemRequest {
  name?: string;
  description?: string | null;
  price?: number; // Price in paise
  category_id?: number;
  is_vegetarian?: boolean;
  is_beverage?: boolean;
  is_available?: boolean;
}

// ========================================
// Category Types
// ========================================

export interface Category {
  id: number;
  name: string;
  created_at: string;
}

export interface CreateCategoryRequest {
  name: string;
}

// ========================================
// Order Types
// ========================================

export interface OrderItem {
  id: number;
  menu_item_id: number;
  menu_item_name: string;
  quantity: number;
  quantity_served: number;
  unit_price: number; // Price in paise
  subtotal: number; // Price in paise
  is_served: boolean;
  is_parcel: boolean;
}

export interface Order {
  id: number;
  order_number: string;
  table_number: number;
  customer_name: string | null;
  /** Instruction for the kitchen/bar, printed in the NOTES section of the chit */
  notes?: string | null;
  status: 'active' | 'paid' | 'canceled';
  order_items: OrderItem[];
  subtotal: number;
  gst_amount: number;
  total_amount: number;
  created_at: string;
  updated_at: string;
  payments: Payment[];
  /** Audit trail - set when the order was canceled (soft-deleted) */
  canceled_at?: string | null;
  canceled_by?: string | null;
  cancel_reason?: string | null;
  /** Audit trail - set when the order was corrected after being created/billed */
  last_edited_at?: string | null;
  last_edited_by?: string | null;
  edit_count?: number;
}

/** An item taken out of (or reduced on) an order after it was placed. Owner-only. */
export interface OrderItemChange {
  id: number;
  menu_item_name: string;
  unit_price: number;
  old_quantity: number;
  /** 0 = the whole line was removed */
  new_quantity: number;
  quantity_served_at_change: number;
  order_status_at_change: string;
  changed_by?: string | null;
  changed_at: string;
}

/** A correction made to an order (item edit, payment change, status change). Owner-only. */
export interface OrderAuditEvent {
  id: number;
  kind: string;
  detail: string;
  changed_by?: string | null;
  changed_at: string;
}

export interface CreateOrderRequest {
  table_number: number;
  customer_name?: string | null;
  /** Instruction for the kitchen/bar, printed in the NOTES section of the chit */
  notes?: string | null;
  items: Array<{
    menu_item_id: number;
    quantity: number;
    is_parcel?: boolean;
  }>;
}

export interface UpdateOrderRequest {
  status?: 'active' | 'paid' | 'canceled';
  customer_name?: string | null;
}

export interface OrderItemsUpdateRequest {
  items: Array<{
    menu_item_id: number;
    quantity: number;
    is_parcel?: boolean;
  }>;
  customer_name?: string | null;
  table_number?: number; // Optional - change table number
}

// ========================================
// Payment Types
// ========================================

export type PaymentMethod = 'upi' | 'cash' | 'card';

export interface Payment {
  id: number;
  payment_method: PaymentMethod;
  amount: number;
  created_at: string;
}

export interface PaymentCreateRequest {
  payment_method: PaymentMethod;
  amount: number;
}

export interface AddPaymentRequest {
  payments: PaymentCreateRequest[];
}

// ========================================
// Order History Types
// ========================================

// ========================================
// Configuration Types
// ========================================

export interface AppConfig {
  restaurant_name: string;
  max_tables: number;
  gst_rate: number;
}

// ========================================
// Error Response Types
// ========================================

export interface ErrorResponse {
  detail: string;
}

// ========================================
// API Request Options
// ========================================

export interface QueryParams {
  available_only?: boolean;
  category_id?: number;
  search?: string;
  status?: 'active' | 'paid' | 'canceled';
  table_number?: number;
  today_only?: boolean;
  date?: string;
  start_date?: string;
  end_date?: string;
  page?: number;
  size?: number;
}

export interface PaymentBreakdown {
  cash: number;
  upi: number;
  card: number;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  size: number;
  pages: number;
  total_revenue?: number;
  payment_breakdown?: PaymentBreakdown;
}
