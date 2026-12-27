import { CircleCheck } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';

export function useSnackbar() {
  const [text, setText] = useState('');
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);

  useEffect(() => () => clearTimeout(timer.current), []);

  const snack = useCallback((next: string) => {
    clearTimeout(timer.current);
    setText(next);
    timer.current = setTimeout(() => setText(''), 5000);
  }, []);

  return { text, snack };
}

export function Snackbar({ text }: { text: string }) {
  return (
    <div role="status" className="pointer-events-none fixed inset-x-4 bottom-24 z-50 flex justify-center md:bottom-6">
      {text && (
        <p className="flex items-center gap-2 rounded-lg border border-border bg-card px-4 py-2 text-sm shadow-md">
          <CircleCheck aria-hidden="true" className="size-4 shrink-0 text-success" />
          {text}
        </p>
      )}
    </div>
  );
}
