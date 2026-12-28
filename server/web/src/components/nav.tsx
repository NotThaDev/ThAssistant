import { Activity, Bot, ChartColumn, History, LogOut, Settings } from 'lucide-react';
import { NavLink } from 'react-router';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';

const LINKS = [
  { to: '/', label: 'Status', icon: Activity, end: true },
  { to: '/board', label: 'Board', icon: Bot, end: false },
  { to: '/settings', label: 'Settings', icon: Settings, end: false },
  { to: '/history', label: 'History', icon: History, end: false },
  { to: '/usage', label: 'Usage', icon: ChartColumn, end: false },
];

type NavProps = { onSignOut: () => void; signingOut: boolean };

export function Nav({ onSignOut, signingOut }: NavProps) {
  return (
    <>
      <header className="fixed inset-x-0 top-0 z-40 flex h-14 items-center gap-2 border-b border-sidebar-border bg-sidebar px-3 text-sidebar-foreground md:hidden">
        <img src="/logo.svg" alt="" width={36} height={36} />
        <span className="flex-1 font-semibold">Tha</span>
        <Button variant="ghost" size="icon" aria-label="Sign out" onClick={onSignOut} disabled={signingOut}>
          <LogOut aria-hidden="true" />
        </Button>
      </header>
      <nav
        aria-label="Sections"
        className="fixed inset-x-0 bottom-0 z-40 grid grid-cols-5 border-t border-sidebar-border bg-sidebar pb-[env(safe-area-inset-bottom)] text-sidebar-foreground md:inset-x-auto md:inset-y-0 md:left-0 md:flex md:w-56 md:flex-col md:gap-1 md:border-t-0 md:border-r md:p-4"
      >
        <div className="hidden items-center gap-3 px-3 pb-6 md:flex">
          <img src="/logo.svg" alt="" width={36} height={36} />
          <span className="text-lg font-semibold">Tha</span>
        </div>
        {LINKS.map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            className={({ isActive }) =>
              cn(
                'flex min-h-11 flex-col items-center justify-center gap-0.5 rounded-lg px-1 py-1 text-[11px] outline-none focus-visible:ring-2 focus-visible:ring-sidebar-ring md:flex-row md:justify-start md:gap-3 md:px-3 md:text-sm',
                isActive ? 'bg-sidebar-accent font-medium text-sidebar-accent-foreground' : 'hover:bg-sidebar-accent/50',
              )
            }
          >
            <Icon aria-hidden="true" className="size-5 shrink-0" />
            {label}
          </NavLink>
        ))}
        <div className="mt-auto hidden md:block">
          <Button variant="ghost" className="w-full justify-start gap-3 px-3 font-normal" onClick={onSignOut} disabled={signingOut}>
            <LogOut aria-hidden="true" className="size-5" />
            Sign out
          </Button>
        </div>
      </nav>
    </>
  );
}
