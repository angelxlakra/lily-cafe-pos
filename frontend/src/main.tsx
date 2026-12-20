import React from 'react'
import ReactDOM from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Routes, Route, Navigate, useSearchParams } from 'react-router-dom'
import { Toaster } from 'sonner'
import { ThemeProvider } from './contexts/ThemeContext.tsx'
import { SidebarProvider } from './context/SidebarContext.tsx'
import AdminLayout from './components/AdminLayout.tsx'
import TablesPage from './pages/TablesPage.tsx'
import OrderPage from './pages/OrderPage.tsx'
import ActiveOrdersPage from './pages/ActiveOrdersPage.tsx'
import LoginPage from './pages/LoginPage.tsx'
import AdminActiveOrdersPage from './pages/AdminActiveOrdersPage.tsx'
import MenuManagementPage from './pages/MenuManagementPage.tsx'
import OrderHistoryPage from './pages/OrderHistoryPage.tsx'
import CountPage from './ops/CountPage.tsx'
import CashCounterPage from './pages/CashCounterPage.tsx'
import AnalyticsPage from './pages/AnalyticsPage.tsx'
import ToolsPage from './pages/ToolsPage.tsx'
import CashDayPage from './pages/CashDayPage.tsx'
import SettingsPage from './pages/SettingsPage.tsx'
import ProtectedRoute from './components/ProtectedRoute.tsx'
import OpsLayout from './ops/OpsLayout.tsx'
import OpsInventoryPage from './ops/OpsInventoryPage.tsx'
import MorningRunPage from './ops/MorningRunPage.tsx'
import DailySheetPage from './ops/DailySheetPage.tsx'
import OpsOrderPage from './ops/OrderPage.tsx'
import VendorsPage from './ops/VendorsPage.tsx'
import StockLogPage from './ops/StockLogPage.tsx'
import SetupPage from './ops/SetupPage.tsx'
import RecipePage from './ops/RecipePage.tsx'
import RecipeChatPage from './ops/RecipeChatPage.tsx'
import RecipesListPage from './ops/RecipesListPage.tsx'
import NewMadeItemPage from './ops/NewMadeItemPage.tsx'
import AttendancePage from './ops/AttendancePage.tsx'
import StaffMonthPage from './ops/StaffMonthPage.tsx'
import StaffPage from './ops/StaffPage.tsx'
import PayPage from './ops/PayPage.tsx'
import WastePage from './ops/WastePage.tsx'
import TransfersPage from './ops/TransfersPage.tsx'
import SalesPage from './ops/SalesPage.tsx'
import { currentBranch, homePath } from './api/client'
import { legacyInventoryPath } from './utils/legacyInventory.ts'
import { useAuth } from './hooks/useAuth'
import './index.css'

// Configure TanStack Query client
const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // Retry failed requests 3 times before giving up
      retry: 3,
      // Retry with exponential backoff (1s, 2s, 4s)
      retryDelay: (attemptIndex) => Math.min(1000 * 2 ** attemptIndex, 30000),
      // Stale time: Data is considered fresh for 5 minutes
      staleTime: 5 * 60 * 1000,
      // Cache time: Keep unused data in cache for 10 minutes
      gcTime: 10 * 60 * 1000,
      // Refetch on window focus for active orders and menu
      refetchOnWindowFocus: true,
      // Refetch on mount only if the data is stale or was invalidated (false
      // never refetched, so a recipe opened after a purchase showed the old price)
      refetchOnMount: true,
    },
    mutations: {
      // Retry mutations once on failure
      retry: 1,
      // Retry after 1 second
      retryDelay: 1000,
    },
  },
})

/** The waiter screens are Lily's floor: Mary's Kitchen takes no orders. */
function LilyFloor({ children }: { children: React.ReactNode }) {
  return currentBranch() === 'mk' ? <Navigate to={homePath()} replace /> : <>{children}</>
}

function LegacyInventoryRedirect() {
  const [params] = useSearchParams()
  const { isOwner, isCheckingAuth } = useAuth()
  if (isCheckingAuth) return null // the role isn't known yet
  return <Navigate to={legacyInventoryPath(params.get('tab'), isOwner)} replace />
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <BrowserRouter>
          <Toaster
            position="top-center"
            expand={false}
            richColors
            closeButton
            duration={3000}
          />
          <Routes>
            {/* Root is the admin door: /login sends anyone already signed in to their home page.
                Waiters open /tables directly. */}
            <Route path="/" element={<Navigate to="/login" replace />} />

            {/* Waiter Interface Routes */}
            <Route path="/tables" element={<LilyFloor><TablesPage /></LilyFloor>} />
            <Route path="/order/:tableNumber" element={<LilyFloor><OrderPage /></LilyFloor>} />
            <Route path="/active-orders" element={<LilyFloor><ActiveOrdersPage /></LilyFloor>} />

            {/* Admin Authentication */}
            <Route path="/login" element={<LoginPage />} />

            {/* Admin Protected Routes */}
            <Route
              element={
                <SidebarProvider>
                  <AdminLayout />
                </SidebarProvider>
              }
            >
              <Route
                path="/admin/active-orders"
                element={
                  <ProtectedRoute lilyOnly>
                    <AdminActiveOrdersPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/admin/menu"
                element={
                  <ProtectedRoute lilyOnly>
                    <MenuManagementPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/admin/order-history"
                element={
                  <ProtectedRoute lilyOnly>
                    <OrderHistoryPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/admin/cash-counter"
                element={
                  <ProtectedRoute>
                    <CashCounterPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/admin/analytics"
                element={
                  <ProtectedRoute requiredRole="owner" lilyOnly>
                    <AnalyticsPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/admin/settings"
                element={
                  <ProtectedRoute requiredRole="owner" lilyOnly>
                    <SettingsPage />
                  </ProtectedRoute>
                }
              />

              {/* Ops pages: same menu, their own look */}
              <Route path="/admin/ops" element={<ProtectedRoute><OpsLayout /></ProtectedRoute>}>
                <Route index element={<Navigate to="/admin/ops/inventory" replace />} />
                <Route path="inventory" element={<OpsInventoryPage />} />
                <Route path="run" element={<MorningRunPage />} />
                <Route path="sheet" element={<DailySheetPage />} />
                <Route path="order" element={<ProtectedRoute requiredRole="owner" lilyOnly><OpsOrderPage /></ProtectedRoute>} />
                <Route path="log" element={<StockLogPage />} />
                <Route path="setup" element={<ProtectedRoute requiredRole="owner"><SetupPage /></ProtectedRoute>} />
                <Route path="recipes" element={<ProtectedRoute requiredRole="owner"><RecipesListPage /></ProtectedRoute>} />
                <Route path="recipes/dish/:menuItemId" element={<ProtectedRoute requiredRole="owner"><RecipePage kind="dish" /></ProtectedRoute>} />
                <Route path="recipes/chat" element={<ProtectedRoute requiredRole="owner"><RecipeChatPage /></ProtectedRoute>} />
                <Route path="recipes/made/new" element={<ProtectedRoute requiredRole="owner"><NewMadeItemPage /></ProtectedRoute>} />
                <Route path="recipes/made/:itemId" element={<ProtectedRoute requiredRole="owner"><RecipePage kind="made" /></ProtectedRoute>} />
                <Route path="attendance" element={<AttendancePage />} />
                <Route path="attendance/staff/:staffId" element={<StaffMonthPage />} />
                <Route path="staff" element={<ProtectedRoute requiredRole="owner"><StaffPage /></ProtectedRoute>} />
                <Route path="pay" element={<ProtectedRoute requiredRole="owner"><PayPage /></ProtectedRoute>} />
                <Route path="waste" element={<WastePage />} />
                <Route path="transfers" element={<TransfersPage />} />
                <Route path="sales" element={<SalesPage />} />
                <Route path="vendors" element={<ProtectedRoute requiredRole="owner" lilyOnly><VendorsPage /></ProtectedRoute>} />
              </Route>
            </Route>

            {/* Standalone unlisted tool — auth required, but no sidebar chrome */}
            <Route
              path="/admin/tools"
              element={
                <ProtectedRoute lilyOnly>
                  <ToolsPage />
                </ProtectedRoute>
              }
            />

            {/* Tonight's count — full screen, no sidebar or bottom nav. Kept outside the
                /admin/ops layout route on purpose so it gets no menu. */}
            <Route path="/admin/ops/count" element={<ProtectedRoute><CountPage /></ProtectedRoute>} />
            {/* Old inventory URLs */}
            <Route path="/admin/inventory" element={<ProtectedRoute><LegacyInventoryRedirect /></ProtectedRoute>} />
            <Route path="/admin/inventory/count" element={<ProtectedRoute><Navigate to="/admin/ops/count" replace /></ProtectedRoute>} />

            {/* Standalone unlisted page — cash counter details for a chosen day */}
            <Route
              path="/admin/cash-day"
              element={
                <ProtectedRoute>
                  <CashDayPage />
                </ProtectedRoute>
              }
            />

            {/* Dev/Testing Routes */}
          </Routes>
        </BrowserRouter>
      </ThemeProvider>
    </QueryClientProvider>
  </React.StrictMode>,
)
