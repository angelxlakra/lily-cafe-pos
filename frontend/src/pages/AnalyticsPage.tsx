
// ========================================
// Analytics Dashboard Page
// Dashboard, plus Ask: questions answered from the cafe's records
// ========================================

import { useState } from 'react';
import AnalyticsDashboard from './analytics/AnalyticsDashboard';
import AskView from './analytics/AskView';
import { ChartLine, ChatCircleDots } from '@phosphor-icons/react';

type ViewMode = 'dashboard' | 'ask';

export default function AnalyticsPage() {
  const [viewMode, setViewMode] = useState<ViewMode>('dashboard');

  // Ask is a page of its own with its own title, so only the switch stays above it.
  const dashboard = viewMode === 'dashboard';

  return (
    <div className="flex flex-col h-full bg-neutral-background">

      <div className={dashboard ? 'flex-1 flex flex-col p-6 md:p-8 overflow-hidden' : 'px-4 pt-4 md:px-8 md:pt-6'}>
        {/* Header */}
        <div className={`${dashboard ? 'mb-6' : 'mb-2'} flex flex-col md:flex-row md:items-center justify-between gap-4 flex-shrink-0`}>
          {dashboard && (
            <div>
              <h1 className="font-heading heading-display text-coffee-brown mb-2">Analytics Dashboard</h1>
              <p className="text-neutral-text-light">View sales, revenue, and performance metrics</p>
            </div>
          )}

          {/* View Toggle */}
          <div className="flex w-full md:w-auto md:ml-auto p-1 rounded-lg border border-neutral-border bg-off-white">
            <button
              onClick={() => setViewMode('dashboard')}
              className={`flex flex-1 md:flex-none items-center justify-center gap-2 min-h-12 px-4 py-2 rounded-md transition-all ${
                viewMode === 'dashboard'
                  ? 'bg-coffee-brown text-white shadow-sm'
                  : 'text-neutral-text-body hover:bg-cream/60'
              }`}
            >
              <ChartLine size={18} weight={viewMode === 'dashboard' ? 'bold' : 'regular'} />
              <span>Dashboard</span>
            </button>
            <button
              onClick={() => setViewMode('ask')}
              className={`flex flex-1 md:flex-none items-center justify-center gap-2 min-h-12 px-4 py-2 rounded-md transition-all ${
                viewMode === 'ask'
                  ? 'bg-coffee-brown text-white shadow-sm'
                  : 'text-neutral-text-body hover:bg-cream/60'
              }`}
            >
              <ChatCircleDots size={18} weight={viewMode === 'ask' ? 'bold' : 'regular'} />
              <span>Ask</span>
            </button>
          </div>
        </div>

        {/* Content Area */}
        <div className={dashboard ? 'flex-1 min-h-0 overflow-y-auto' : undefined}>
          {viewMode === 'dashboard' ? (
            <AnalyticsDashboard />
          ) : (
            <AskView />
          )}
        </div>
      </div>
    </div>
  );
}
