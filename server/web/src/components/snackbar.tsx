import { CircleCheck, X } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';

export function useSnackbar() {
  const [text, setText] = useState('');
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);

  useEffect(() => () => clearTimeout(timer.current), []);

  const dismiss = useCallback(() => {
    clearTimeout(timer.current);
    setText('');
  }, []);

  const snack = useCallback((next: string) => {
    clearTimeout(timer.current);
    setText(next);
    timer.current = setTimeout(() => setText(''), 5000);
  }, []);

  return { text, snack, dismiss };
}

// The status element is always mounted, so it exists before the text arrives; the box and its button only with a text.
export function Snackbar({ text, onDismiss }: { text: string; onDismiss: () => void }) {
  return (
    <div className="pointer-events-none fixed inset-x-4 top-16 z-[60] flex justify-center md:left-56 md:top-4">
      <div
        className={cn(
          text && 'pointer-events-auto flex items-center gap-2 rounded-lg border border-border bg-card py-2 pr-1 pl-4 text-sm shadow-md',
        )}
      >
        {text && <CircleCheck aria-hidden="true" className="size-4 shrink-0 text-success" />}
        <p role="status">{text}</p>
        {text && (
          <Button variant="ghost" size="icon" aria-label="Dismiss" className="-my-2" onClick={onDismiss}>
            <X aria-hidden="true" />
          </Button>
        )}
      </div>
    </div>
  );
}
