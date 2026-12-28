import { CircleCheck, CircleX, Info, TriangleAlert } from 'lucide-react';
import type { ReactNode } from 'react';
import { cn } from '@/lib/utils';
import type { Kind, Message } from '@/lib/message';

const ICONS = { ok: CircleCheck, warning: TriangleAlert, failed: CircleX, info: Info } as const;
const COLORS = { ok: 'text-success', warning: 'text-warning', failed: 'text-destructive', info: '' } as const;

export function MessageText({ kind, children, className }: { kind: Kind | ''; children: ReactNode; className?: string }) {
  if (!kind) return <span className={className}>{children}</span>;
  const Icon = ICONS[kind];
  return (
    <span className={cn('inline-flex items-center gap-2', COLORS[kind], className)}>
      <Icon aria-hidden="true" className="size-4 shrink-0" />
      {children}
    </span>
  );
}

// The element must exist before the text arrives, or screen readers skip the update.
export function Live({ message, role = 'status', className }: { message: Message | null; role?: 'status' | 'alert'; className?: string }) {
  return (
    <div role={role} className={className}>
      {message && message[1] ? <MessageText kind={message[0]}>{message[1]}</MessageText> : null}
    </div>
  );
}
