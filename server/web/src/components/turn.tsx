import { ChevronRight } from 'lucide-react';
import { formatDate, formatJson } from '@/lib/format';
import type { Turn } from '@/lib/history';

const SOURCE_LABELS = { ai: 'AI', local: 'Local' } as const;

export function TurnView({ turn }: { turn: Turn }) {
  const tools = Array.isArray(turn.tools) ? turn.tools : [];
  const label = turn.source ? SOURCE_LABELS[turn.source] : null;

  return (
    <article className="space-y-3">
      <p className="text-sm text-muted-foreground">{formatDate(turn.created_at)}</p>
      <p className="font-medium break-words">{turn.question ?? ''}</p>
      <p className="whitespace-pre-wrap break-words">
        {turn.answer || '(no answer)'}
        {label && (
          <span className="ml-2 rounded-md border border-border px-1.5 py-0.5 align-middle text-xs text-muted-foreground">{label}</span>
        )}
      </p>
      <details className="group rounded-lg border border-border">
        <summary className="flex min-h-11 cursor-pointer items-center rounded-lg px-3 text-sm font-medium outline-none focus-visible:ring-3 focus-visible:ring-ring">
          <ChevronRight aria-hidden="true" className="mr-2 size-4 shrink-0 transition-transform group-open:rotate-90" />
          Tools used ({tools.length})
        </summary>
        <div className="space-y-3 border-t border-border p-3">
          {tools.length === 0 && <p className="text-sm text-muted-foreground">No tools were used.</p>}
          {tools.map((tool, index) => (
            <div key={index} className="space-y-1">
              <p className="font-medium break-words">{tool.name}</p>
              <p className="text-sm text-muted-foreground">Arguments</p>
              <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-md bg-muted p-2 text-xs">
                {formatJson(tool.arguments)}
              </pre>
              <p className="text-sm text-muted-foreground">Result</p>
              <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-md bg-muted p-2 text-xs">
                {formatJson(tool.result)}
              </pre>
            </div>
          ))}
        </div>
      </details>
    </article>
  );
}
