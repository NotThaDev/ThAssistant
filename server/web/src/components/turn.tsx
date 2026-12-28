import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogTitle, DialogTrigger } from '@/components/ui/dialog';
import { formatDate, formatJson } from '@/lib/format';
import type { Turn } from '@/lib/history';

// Solid colors: a light tint of the same color stays under 4.5:1.
const SOURCES = {
  ai: { label: 'AI', color: 'bg-primary text-primary-foreground' },
  local: { label: 'Local', color: 'bg-success text-background' },
} as const;

type Tool = Turn['tools'][number];

export function TurnView({ turn }: { turn: Turn }) {
  const tools = Array.isArray(turn.tools) ? turn.tools : [];
  const source = turn.source ? SOURCES[turn.source] : null;
  const [open, setOpen] = useState(false);
  // A copy, so a new exchange neither changes nor closes the open dialog.
  const [shown, setShown] = useState<Tool[]>([]);

  return (
    <article className="min-w-0 space-y-3">
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm text-muted-foreground">{formatDate(turn.created_at)}</p>
        {source && <span className={`rounded-md px-1.5 py-0.5 text-xs font-medium ${source.color}`}>{source.label}</span>}
      </div>
      <div className="max-w-4xl space-y-3">
        <p className="font-medium break-words">{turn.question ?? ''}</p>
        <p className="whitespace-pre-wrap break-words">{turn.answer || '(no answer)'}</p>
      </div>
      <Dialog
        open={open}
        onOpenChange={(next) => {
          if (next) setShown(tools);
          setOpen(next);
        }}
      >
        {tools.length > 0 && <DialogTrigger render={<Button variant="link" className="-my-3 px-0" />}>Tools used ({tools.length})</DialogTrigger>}
        <DialogContent className="max-h-[85dvh] grid-rows-[auto_minmax(0,1fr)] sm:max-w-2xl">
          <DialogTitle className="pr-12">Tools used</DialogTitle>
          <div
            role="region"
            aria-label="Tools used"
            tabIndex={0}
            className="min-h-0 min-w-0 space-y-4 overflow-y-auto p-2 rounded-lg outline-none focus-visible:ring-3 focus-visible:ring-ring"
          >
            {shown.map((tool, index) => (
              <div key={index} className="min-w-0 space-y-1">
                <p className="font-medium break-words">{tool.name}</p>
                <p className="text-sm text-muted-foreground">Arguments</p>
                <pre className="max-h-64 overflow-auto whitespace-pre-wrap wrap-anywhere rounded-md bg-muted p-2 text-xs">
                  {formatJson(tool.arguments)}
                </pre>
                <p className="text-sm text-muted-foreground">Result</p>
                <pre className="max-h-64 overflow-auto whitespace-pre-wrap wrap-anywhere rounded-md bg-muted p-2 text-xs">
                  {formatJson(tool.result)}
                </pre>
              </div>
            ))}
          </div>
        </DialogContent>
      </Dialog>
    </article>
  );
}
