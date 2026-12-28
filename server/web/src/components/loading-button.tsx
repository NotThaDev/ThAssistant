import { LoaderCircle } from 'lucide-react';
import type { ComponentProps } from 'react';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';

type Props = ComponentProps<typeof Button> & { loading: boolean; loadingLabel: string };

// Shows only a spinner while loading; the text stays in the layout so the width does not change.
export function LoadingButton({ loading, loadingLabel, children, className, ...props }: Props) {
  return (
    <Button
      {...props}
      focusableWhenDisabled={loading}
      disabled={loading || props.disabled}
      aria-busy={loading || undefined}
      aria-label={loading ? loadingLabel : undefined}
      className={cn('relative', className)}
    >
      <span className={cn(loading && 'invisible')}>{children}</span>
      {loading && <LoaderCircle aria-hidden="true" className="absolute size-4 animate-spin" />}
    </Button>
  );
}
