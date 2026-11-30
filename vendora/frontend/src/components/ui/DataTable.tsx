'use client';

import {
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type SortingState,
} from '@tanstack/react-table';
import { useState } from 'react';
import { ArrowDown, ArrowUp, ChevronsUpDown } from 'lucide-react';
import { cn } from '@/lib/cn';

/**
 * Thin TanStack wrapper that renders the Vendora table skin:
 * sticky uppercase header, right-aligned numeric columns, hairline rows.
 */
export function DataTable<T>({
  data,
  columns,
  onRowClick,
  emptyState,
  rowKey,
  initialSorting = [],
  dense = false,
}: {
  data: T[];
  columns: ColumnDef<T, unknown>[];
  onRowClick?: (row: T) => void;
  emptyState?: React.ReactNode;
  rowKey: (row: T) => string;
  initialSorting?: SortingState;
  dense?: boolean;
}) {
  const [sorting, setSorting] = useState<SortingState>(initialSorting);
  const table = useReactTable({
    data,
    columns,
    state: { sorting },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  });

  if (data.length === 0 && emptyState) return <>{emptyState}</>;

  return (
    <div className="overflow-x-auto">
      <table className="vnd-table">
        <thead>
          {table.getHeaderGroups().map((headerGroup) => (
            <tr key={headerGroup.id}>
              {headerGroup.headers.map((header) => {
                const sorted = header.column.getIsSorted();
                const meta = header.column.columnDef.meta as { align?: 'right' } | undefined;
                const canSort = header.column.getCanSort();
                return (
                  <th
                    key={header.id}
                    className={cn(meta?.align === 'right' && 'num', canSort && 'cursor-pointer select-none')}
                    onClick={canSort ? header.column.getToggleSortingHandler() : undefined}
                    aria-sort={sorted === 'asc' ? 'ascending' : sorted === 'desc' ? 'descending' : undefined}
                  >
                    <span className={cn('inline-flex items-center gap-1', meta?.align === 'right' && 'flex-row-reverse')}>
                      {flexRender(header.column.columnDef.header, header.getContext())}
                      {canSort ? (
                        sorted === 'asc' ? (
                          <ArrowUp size={11} className="text-ink-secondary" aria-hidden />
                        ) : sorted === 'desc' ? (
                          <ArrowDown size={11} className="text-ink-secondary" aria-hidden />
                        ) : (
                          <ChevronsUpDown size={11} className="text-ink-muted/60" aria-hidden />
                        )
                      ) : null}
                    </span>
                  </th>
                );
              })}
            </tr>
          ))}
        </thead>
        <tbody>
          {table.getRowModel().rows.map((row) => (
            <tr
              key={rowKey(row.original)}
              onClick={onRowClick ? () => onRowClick(row.original) : undefined}
              className={cn(onRowClick && 'cursor-pointer')}
            >
              {row.getVisibleCells().map((cell) => {
                const meta = cell.column.columnDef.meta as { align?: 'right' } | undefined;
                return (
                  <td key={cell.id} className={cn(meta?.align === 'right' && 'num', dense && 'py-2')}>
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

declare module '@tanstack/react-table' {
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  interface ColumnMeta<TData, TValue> {
    align?: 'left' | 'right';
  }
}
