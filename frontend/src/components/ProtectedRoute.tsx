// ========================================
// Protected Route Component
// Requires authentication to access
// ========================================

import { ReactNode } from 'react';
import { Navigate } from 'react-router-dom';
import { useAuth } from '../hooks/useAuth';
import LoadingSpinner from './LoadingSpinner';
import type { UserRole } from '../types';
import { homePath, tokenClaims } from '../api/client';

interface ProtectedRouteProps {
  children: ReactNode;
  requiredRole?: UserRole;
  /** Orders, billing and the menu: Lily Cafe only, so a Mary's Kitchen login is sent home. */
  lilyOnly?: boolean;
}

/**
 * Wrapper component that protects routes requiring authentication.
 * Redirects to login page if user is not authenticated.
 * Optionally checks for specific role requirements.
 *
 * @example
 * ```tsx
 * // Basic authentication protection
 * <Route
 *   path="/admin/orders"
 *   element={
 *     <ProtectedRoute>
 *       <AdminOrdersPage />
 *     </ProtectedRoute>
 *   }
 * />
 *
 * // Owner-only route protection
 * <Route
 *   path="/admin/analytics"
 *   element={
 *     <ProtectedRoute requiredRole="owner">
 *       <AnalyticsPage />
 *     </ProtectedRoute>
 *   }
 * />
 * ```
 */
export default function ProtectedRoute({ children, requiredRole, lilyOnly }: ProtectedRouteProps) {
  const { isAuthenticated, role, isCheckingAuth } = useAuth();

  if (!isAuthenticated) {
    // Redirect to login page if not authenticated
    return <Navigate to="/login" replace />;
  }

  if (lilyOnly && tokenClaims().branch === 'mk') {
    return <Navigate to={homePath()} replace />;
  }

  // The role arrives from /auth/verify a moment after mount. Redirecting
  // while it is still unknown sent the owner away from their own pages.
  if (requiredRole && isCheckingAuth) {
    return (
      <div className="min-h-dvh grid place-items-center bg-neutral-background">
        <LoadingSpinner size="lg" className="text-coffee-brown" />
        <span className="sr-only">Checking your access…</span>
      </div>
    );
  }

  // Check role requirement if specified
  if (requiredRole && role !== requiredRole) {
    // Redirect to active orders page if user doesn't have required role
    return <Navigate to={homePath()} replace />;
  }

  // Render children if authenticated and has required role (if specified)
  return <>{children}</>;
}
