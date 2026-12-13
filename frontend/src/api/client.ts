// ========================================
// Axios Client Configuration
// Lily Cafe POS System - Frontend
// ========================================

import { clearCostingDrafts } from '../utils/costing';
import axios, {
  AxiosError,
  AxiosInstance,
  InternalAxiosRequestConfig,
} from "axios";
import type {
  User,
  LoginRequest,
  LoginResponse,
  MenuItem,
  CreateMenuItemRequest,
  UpdateMenuItemRequest,
  CreateCategoryRequest,
  Category,
  Order,
  OrderItemChange,
  OrderAuditEvent,
  CreateOrderRequest,
  UpdateOrderRequest,
  OrderItemsUpdateRequest,
  AddPaymentRequest,
  Payment,
  QueryParams,
  PaginatedResponse,
  AppConfig,
} from "../types";

// ========================================
// Constants
// ========================================

/**
 * Get the backend API base URL dynamically based on the current hostname.
 * If running on localhost, uses localhost. Otherwise uses the same IP/hostname.
 */
const getApiBaseUrl = (): string => {
  // Allow manual override via environment variable
  if (import.meta.env.VITE_API_BASE_URL) {
    return import.meta.env.VITE_API_BASE_URL;
  }

  // Detect current hostname from window location
  const currentHost =
    typeof window !== "undefined" ? window.location.hostname : "localhost";

  // Use localhost for 127.0.0.1 or localhost
  const backendHost =
    currentHost === "127.0.0.1" || currentHost === "localhost"
      ? "localhost"
      : currentHost;

  // Backend runs on port 8000
  return `http://${backendHost}:8000`;
};

const API_BASE_URL = getApiBaseUrl();
const TOKEN_KEY = "lily_cafe_auth_token";

// ========================================
// Axios Instance
// ========================================

const apiClient: AxiosInstance = axios.create({
  baseURL: `${API_BASE_URL}/api/v1`,
  timeout: 10000,
  headers: {
    "Content-Type": "application/json",
  },
});

// ========================================
// Token Management
// ========================================

export const getAuthToken = (): string | null => {
  return localStorage.getItem(TOKEN_KEY);
};

export const setAuthToken = (token: string): void => {
  localStorage.setItem(TOKEN_KEY, token);
};

export const removeAuthToken = (): void => {
  localStorage.removeItem(TOKEN_KEY);
};

// ========================================
// Branch: Lily Cafe or Mary's Kitchen
// ========================================

export type Branch = "lily" | "mk";
const BRANCH_KEY = "lily_cafe_branch";

/** What the stored token says, read without a request: role and branch (Lily when unknown). */
export const tokenClaims = (): { role: string | null; branch: Branch } => {
  try {
    const payload = getAuthToken()!.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
    const claims = JSON.parse(atob(payload));
    return { role: claims.role ?? null, branch: claims.branch === "mk" ? "mk" : "lily" };
  } catch {
    return { role: null, branch: "lily" };
  }
};

/** Home for the branch being worked in: Mary's Kitchen takes no orders, so it starts on its inventory. */
export const homePath = (): string =>
  currentBranch() === "mk" ? "/admin/ops/inventory" : "/admin/active-orders";

/** The branch the owner picked with the Lily / Mary's switch; null until they pick one. */
export const getChosenBranch = (): Branch | null => {
  try {
    const b = localStorage.getItem(BRANCH_KEY);
    return b === "lily" || b === "mk" ? b : null;
  } catch {
    return null;
  }
};

export const setChosenBranch = (branch: Branch | null): void => {
  try {
    if (branch) localStorage.setItem(BRANCH_KEY, branch);
    else localStorage.removeItem(BRANCH_KEY);
  } catch {
    // Private mode: the switch lasts until reload.
  }
};

/** The owner's Lily / Mary's switch. Reloads, since cached data belongs to the old branch. */
export const pickBranch = (branch: Branch): void => {
  if (branch === currentBranch()) return;
  setChosenBranch(branch);
  window.location.reload();
};

/** The branch every request works in: the owner's choice, else the login's own. */
export const currentBranch = (): Branch => {
  const { role, branch } = tokenClaims();
  return role === "owner" ? getChosenBranch() ?? branch : branch;
};

// ========================================
// Request Interceptor
// ========================================

apiClient.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    // Add JWT token to headers if available
    const token = getAuthToken();
    if (token && config.headers) {
      config.headers.Authorization = `Bearer ${token}`;
      // Only the owner may name a branch; anyone else is held to their login's.
      if (tokenClaims().role === "owner") config.headers["X-Branch"] = currentBranch();
    }
    return config;
  },
  (error: AxiosError) => {
    return Promise.reject(error);
  }
);

// ========================================
// Response Interceptor
// ========================================

apiClient.interceptors.response.use(
  (response) => {
    // Return response data directly
    return response;
  },
  (error: AxiosError) => {
    // Handle 401 Unauthorized - token expired or invalid
    if (error.response?.status === 401) {
      removeAuthToken();
      // Optionally redirect to login page
      // window.location.href = '/login';
    }

    // Handle network errors
    if (!error.response) {
      console.error("Network error:", error.message);
    }

    return Promise.reject(error);
  }
);

// ========================================
// Authentication API
// ========================================

export const authApi = {
  /**
   * Login with username and password
   */
  login: async (credentials: LoginRequest): Promise<LoginResponse> => {
    const response = await apiClient.post<LoginResponse>(
      "/auth/login",
      credentials
    );
    // Save token to localStorage
    if (response.data.access_token) {
      setAuthToken(response.data.access_token);
    }
    return response.data;
  },

  /**
   * Logout - clear token
   */
  logout: (): void => {
    removeAuthToken();
    setChosenBranch(null);
    // Only on a real sign-out, not an expired token: the owner's unsaved recipe survives a re-login.
    clearCostingDrafts();
  },

  /**
   * Check if user is authenticated
   */
  isAuthenticated: (): boolean => {
    return getAuthToken() !== null;
  },

  /**
   * Verify token and get current user with role
   */
  verifyToken: async (): Promise<User> => {
    const response = await apiClient.get<User>('/auth/verify');
    return response.data;
  },
};

// ========================================
// Menu Items API
// ========================================

export const menuApi = {
  /**
   * Get all menu items with optional filters
   */
  getMenuItems: async (params?: QueryParams): Promise<MenuItem[]> => {
    const response = await apiClient.get<MenuItem[]>("/menu", {
      params,
    });
    return response.data;
  },

  /**
   * Get a single menu item by ID
   */
  getMenuItem: async (id: number): Promise<MenuItem> => {
    const response = await apiClient.get<MenuItem>(`/menu/${id}`);
    return response.data;
  },

  /**
   * Create a new menu item (requires auth)
   */
  createMenuItem: async (data: CreateMenuItemRequest): Promise<MenuItem> => {
    const response = await apiClient.post<MenuItem>("/menu", data);
    return response.data;
  },

  /**
   * Update an existing menu item (requires auth)
   */
  updateMenuItem: async (
    id: number,
    data: UpdateMenuItemRequest
  ): Promise<MenuItem> => {
    const response = await apiClient.patch<MenuItem>(`/menu/${id}`, data);
    return response.data;
  },

  /**
   * Delete (soft delete) a menu item (requires auth)
   */
  deleteMenuItem: async (id: number): Promise<{ message: string }> => {
    const response = await apiClient.delete<{ message: string }>(`/menu/${id}`);
    return response.data;
  },
};

// ========================================
// Categories API
// ========================================

export const categoriesApi = {
  /**
   * Get all categories
   */
  getCategories: async (): Promise<Category[]> => {
    const response = await apiClient.get<Category[]>("/categories");
    return response.data;
  },

  /**
   * Create a new category (requires auth)
   */
  createCategory: async (data: CreateCategoryRequest): Promise<Category> => {
    const response = await apiClient.post<Category>("/categories", data);
    return response.data;
  },
};

// ========================================
// Orders API
// ========================================

export const ordersApi = {
  /**
   * Create a new order or update existing order
   */
  createOrUpdateOrder: async (
    data: CreateOrderRequest
  ): Promise<Order> => {
    const response = await apiClient.post<Order>("/orders", data);
    return response.data;
  },

  /**
   * Get all active (unpaid) orders
   */
  getActiveOrders: async (): Promise<Order[]> => {
    const response = await apiClient.get<Order[]>(
      "/orders/active"
    );
    return response.data;
  },

  /**
   * Get a single order by ID with full details
   */
  getOrderById: async (id: number): Promise<Order> => {
    const response = await apiClient.get<Order>(`/orders/${id}`);
    return response.data;
  },

  /**
   * Items removed or reduced after the order was placed (owner only)
   */
  getAuditEvents: async (id: number): Promise<OrderAuditEvent[]> => {
    const response = await apiClient.get<OrderAuditEvent[]>(`/orders/${id}/audit`);
    return response.data;
  },

  getItemChanges: async (id: number): Promise<OrderItemChange[]> => {
    const response = await apiClient.get<OrderItemChange[]>(`/orders/${id}/item-changes`);
    return response.data;
  },

  /**
   * Update an order (admin only, requires auth)
   */
  updateOrder: async (
    id: number,
    data: OrderItemsUpdateRequest
  ): Promise<Order> => {
    const response = await apiClient.put<Order>(`/orders/${id}`, data);
    return response.data;
  },

  /**
   * Cancel an order (requires auth).
   *
   * The order is soft-deleted: it stays in order history stamped with who
   * canceled it and why. Voiding an already-billed order needs the owner login.
   */
  cancelOrder: async (
    id: number,
    reason?: string
  ): Promise<{ message: string }> => {
    const response = await apiClient.delete<{ message: string }>(
      `/orders/${id}`,
      { data: reason ? { reason } : undefined }
    );
    return response.data;
  },

  /**
   * Restore a canceled order back to active (or paid). Owner only.
   */
  reopenOrder: async (id: number): Promise<Order> => {
    const response = await apiClient.post<Order>(`/orders/${id}/reopen`);
    return response.data;
  },

  /**
   * Get order history with optional filters (requires auth)
   */
  getOrderHistory: async (
    params?: QueryParams
  ): Promise<PaginatedResponse<Order>> => {
    const response = await apiClient.get<PaginatedResponse<Order>>("/orders/history", {
      params,
    });
    return response.data;
  },

  /**
   * Update order status or customer name
   */
  patchOrder: async (id: number, data: UpdateOrderRequest): Promise<Order> => {
    const response = await apiClient.patch<Order>(`/orders/${id}`, data);
    return response.data;
  },

  /**
   * Update the served quantity of an order item (supports partial serving)
   */
  updateItemServedStatus: async (
    orderId: number,
    itemId: number,
    quantityToServe: number
  ): Promise<{ message: string; item_id: number; quantity_served: number; is_served: boolean }> => {
    const response = await apiClient.patch<{ message: string; item_id: number; quantity_served: number; is_served: boolean }>(
      `/orders/${orderId}/items/${itemId}/served?quantity_to_serve=${quantityToServe}`
    );
    return response.data;
  },

  /**
   * Set the absolute served quantity of an order item
   */
  setItemServedQuantity: async (
    orderId: number,
    itemId: number,
    quantityServed: number
  ): Promise<{ message: string; item_id: number; quantity_served: number; is_served: boolean }> => {
    const response = await apiClient.put<{ message: string; item_id: number; quantity_served: number; is_served: boolean }>(
      `/orders/${orderId}/items/${itemId}/served-quantity?quantity_served=${quantityServed}`
    );
    return response.data;
  },
};

// ========================================
// Payments API
// ========================================

export const paymentsApi = {
  /**
   * Add payment(s) to an order (requires auth)
   */
  addPayments: async (
    orderId: number,
    data: AddPaymentRequest
  ): Promise<Payment[]> => {
    const response = await apiClient.post<Payment[]>(
      `/orders/${orderId}/payments/batch`,
      data
    );
    return response.data;
  },

  /**
   * Update/replace all payments for an order (requires auth)
   */
  updatePayments: async (
    orderId: number,
    data: AddPaymentRequest
  ): Promise<Payment[]> => {
    const response = await apiClient.put<Payment[]>(
      `/orders/${orderId}/payments`,
      data
    );
    return response.data;
  },

  /**
   * Generate and download receipt PDF
   */
  getReceipt: async (orderId: number): Promise<Blob> => {
    const response = await apiClient.get(`/orders/${orderId}/receipt`, {
      responseType: "blob",
    });
    return response.data;
  },

  /**
   * Print receipt (opens print dialog)
   */
  printReceipt: async (orderId: number): Promise<void> => {
    const blob = await paymentsApi.getReceipt(orderId);
    const url = window.URL.createObjectURL(blob);
    const printWindow = window.open(url, "_blank");
    if (printWindow) {
      printWindow.addEventListener("load", () => {
        printWindow.print();
        window.URL.revokeObjectURL(url);
      });
    }
  },
};

// ========================================
// Configuration API
// ========================================

export const configApi = {
  /**
   * Get app configuration
   */
  getConfig: async (): Promise<AppConfig> => {
    const response = await apiClient.get<AppConfig>("/config");
    return response.data;
  },
};

// ========================================
// Export default API client
// ========================================

export default apiClient;
