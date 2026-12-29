import type { ReactNode } from 'react';
import { Card, CardContent } from '@/components/ui/card';
import { Skeleton } from '@/components/ui/skeleton';

// Pages always render it, so the "Loading..." announcement exists before the data arrives.
export function Loading({ active, children }: { active: boolean; children: ReactNode }) {
  return (
    <>
      <div role="status" className="sr-only">
        {active ? 'Loading...' : ''}
      </div>
      {active && <div aria-hidden="true">{children}</div>}
    </>
  );
}

function CardShape({ lines }: { lines: number }) {
  return (
    <Card>
      <CardContent className="space-y-3">
        <Skeleton className="h-5 w-40" />
        {Array.from({ length: lines }, (_, i) => (
          <Skeleton key={i} className="h-10 w-full" />
        ))}
      </CardContent>
    </Card>
  );
}

function TileShape() {
  return (
    <div className="space-y-2 rounded-xl border border-border bg-card p-4">
      <Skeleton className="h-3 w-16" />
      <Skeleton className="h-5 w-20" />
    </div>
  );
}

function TurnShape() {
  return (
    <Card className="min-w-0">
      <CardContent className="space-y-3">
        <div className="flex items-center justify-between gap-2">
          <Skeleton className="h-4 w-32" />
          <Skeleton className="h-4 w-12" />
        </div>
        <Skeleton className="h-4 w-3/4" />
        <Skeleton className="h-16 w-full" />
      </CardContent>
    </Card>
  );
}

export function AppFrame() {
  return (
    <>
      <div className="fixed inset-x-0 top-0 z-40 h-14 border-b border-sidebar-border bg-sidebar md:hidden" />
      <div className="fixed inset-y-0 left-0 hidden w-56 border-r border-sidebar-border bg-sidebar md:block" />
      <main className="min-h-dvh pt-14 md:pt-0 md:pl-56">
        <div className="mx-auto max-w-screen-2xl space-y-4 p-4 md:p-6">
          <Skeleton className="h-8 w-40" />
          <div className="grid gap-4 md:grid-cols-3">
            <TileShape />
            <TileShape />
            <TileShape />
          </div>
        </div>
      </main>
    </>
  );
}

export function BoardSkeleton() {
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-6">
        {Array.from({ length: 6 }, (_, i) => (
          <TileShape key={i} />
        ))}
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        <CardShape lines={2} />
        <CardShape lines={2} />
      </div>
    </div>
  );
}

export function StatusSkeleton() {
  return (
    <div className="space-y-4">
      <div className="grid gap-4 md:grid-cols-3">
        <TileShape />
        <TileShape />
        <TileShape />
      </div>
      <CardShape lines={2} />
    </div>
  );
}

export function HistorySkeleton() {
  return (
    <div className="space-y-4">
      {Array.from({ length: 4 }, (_, i) => (
        <TurnShape key={i} />
      ))}
    </div>
  );
}

export function UsageSkeleton() {
  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-3">
        <TileShape />
        <TileShape />
        <TileShape />
      </div>
      <CardShape lines={2} />
      <div className="grid gap-4 lg:grid-cols-2">
        <CardShape lines={3} />
        <CardShape lines={3} />
      </div>
      <CardShape lines={3} />
    </div>
  );
}

function SectionShape({ lines }: { lines: number }) {
  return (
    <Card>
      <CardContent className="grid gap-4 lg:grid-cols-[14rem_minmax(0,1fr)] lg:gap-8">
        <div className="space-y-2">
          <Skeleton className="h-5 w-32" />
          <Skeleton className="h-4 w-48 max-w-full" />
        </div>
        <div className="min-w-0 space-y-3">
          {Array.from({ length: lines }, (_, i) => (
            <Skeleton key={i} className="h-10 w-full" />
          ))}
        </div>
      </CardContent>
    </Card>
  );
}

export function SettingsSkeleton() {
  return (
    <div className="space-y-4">
      <SectionShape lines={1} />
      <SectionShape lines={4} />
      <SectionShape lines={1} />
    </div>
  );
}

export function BoardsListSkeleton() {
  return (
    <div className="space-y-2">
      {Array.from({ length: 2 }, (_, i) => (
        <div key={i} className="flex items-center justify-between gap-3 rounded-lg border border-border p-3">
          <div className="min-w-0 flex-1 space-y-2">
            <Skeleton className="h-4 w-48 max-w-full" />
            <Skeleton className="h-3 w-32" />
          </div>
          <Skeleton className="h-11 w-24" />
        </div>
      ))}
    </div>
  );
}
