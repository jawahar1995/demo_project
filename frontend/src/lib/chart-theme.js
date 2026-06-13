/**
 * Theme-aware color tokens for Recharts and SVG components.
 * Reads the current dark/light mode from the document's class list.
 */
export function useChartColors() {
  const isDark = typeof document !== 'undefined' && document.documentElement.classList.contains('dark');
  return {
    grid: isDark ? '#374151' : '#E5E7EB',
    tick: isDark ? '#9CA3AF' : '#6B7280',
    tooltipBg: isDark ? '#1F2937' : '#FFFFFF',
    tooltipText: isDark ? '#F3F4F6' : '#111827',
    swimLaneEven: isDark ? '#1f2937' : '#ffffff',
    swimLaneOdd: isDark ? '#111827' : '#f9fafb',
    swimLaneStroke: isDark ? '#374151' : '#e5e7eb',
    swimLaneText: isDark ? '#9CA3AF' : '#6b7280',
    nodeFill: isDark ? '#374151' : '#fff',
    nodeStroke: isDark ? '#4b5563' : '#d1d5db',
    nodeText: isDark ? '#e5e7eb' : '#1f2937',
    edgeStroke: isDark ? '#6b7280' : '#9ca3af',
  };
}
