import { Info as InfoIcon } from 'lucide-react';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';

// Opens on hover like a tooltip; the 44px touch area on coarse pointers keeps the icon usable on phones.
export function Info({ label, text, id }: { label: string; text: string; id?: string }) {
  if (!text) return null;
  return (
    <>
      <Popover>
        <PopoverTrigger
          openOnHover
          delay={0}
          aria-label={label}
          className="-m-1 inline-flex size-6 shrink-0 cursor-default items-center justify-center rounded-full text-muted-foreground outline-none hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring pointer-coarse:-m-3.5 pointer-coarse:size-11"
        >
          <InfoIcon aria-hidden="true" className="size-4" />
        </PopoverTrigger>
        <PopoverContent side="top" className="w-fit max-w-xs bg-foreground px-3 py-1.5 text-xs text-background ring-0">
          {text}
        </PopoverContent>
      </Popover>
      {id && (
        <span id={id} className="sr-only">
          {text}
        </span>
      )}
    </>
  );
}
