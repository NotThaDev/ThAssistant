import type { ReactNode, Ref } from 'react';
import { Card, CardContent } from '@/components/ui/card';

// Title and description on the left, the fields on the right (stacked on narrow screens).
export function Section({
  title,
  description,
  headingRef,
  children,
}: {
  title: string;
  description: string;
  headingRef?: Ref<HTMLHeadingElement>;
  children: ReactNode;
}) {
  return (
    <Card>
      <CardContent className="grid gap-4 lg:grid-cols-[14rem_minmax(0,1fr)] lg:gap-8">
        <div className="space-y-1">
          <h2 ref={headingRef} tabIndex={headingRef ? -1 : undefined} className="text-base font-semibold outline-none">
            {title}
          </h2>
          <p className="text-sm text-muted-foreground">{description}</p>
        </div>
        <div className="min-w-0 space-y-4">{children}</div>
      </CardContent>
    </Card>
  );
}
