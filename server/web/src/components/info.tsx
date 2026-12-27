import { Info as InfoIcon } from 'lucide-react';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';

// The button has a 44px touch area; the negative margin keeps its footprint at the icon size.
export function Info({ label, text, id }: { label: string; text: string; id?: string }) {
  if (!text) return null;
  return (
    <>
      <Popover>
        <PopoverTrigger
          aria-label={label}
          className="-m-3.5 inline-flex size-11 shrink-0 items-center justify-center rounded-full text-muted-foreground outline-none hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring"
        >
          <InfoIcon aria-hidden="true" className="size-4" />
        </PopoverTrigger>
        <PopoverContent className="w-64">{text}</PopoverContent>
      </Popover>
      {id && (
        <span id={id} className="sr-only">
          {text}
        </span>
      )}
    </>
  );
}
