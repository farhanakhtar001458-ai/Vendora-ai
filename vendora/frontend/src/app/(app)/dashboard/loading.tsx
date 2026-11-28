import { CardSkeleton, TableSkeleton } from '@/components/ui/primitives';

export default function DashboardLoading() {
  return (
    <div className="space-y-4">
      <div className="mb-6 space-y-2">
        <div className="vnd-skeleton h-3 w-32" />
        <div className="vnd-skeleton h-7 w-64" />
        <div className="vnd-skeleton h-3.5 w-96" />
      </div>
      <CardSkeleton />
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="vnd-card h-56 lg:col-span-2" />
        <div className="vnd-card h-56" />
      </div>
      <TableSkeleton rows={4} columns={4} />
    </div>
  );
}
