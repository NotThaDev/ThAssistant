import type { ReactNode } from 'react';
import { LoadingButton } from '@/components/loading-button';
import { MessageText } from '@/components/message';
import { Button } from '@/components/ui/button';
import type { FirmwareState, Source } from '@/lib/firmware-source';

export type SourceLabels = { update: string; reinstall: string; build: string };

type Props = {
  firmware: FirmwareState | null; // null while loading
  error: string | null;
  installed: string | null;
  disabled: boolean;
  busy: Source | null; // which button shows the spinner
  labels: SourceLabels;
  onPick: (source: Source) => void;
  onCheck: () => void;
};

// The error lines of a failed build, scrolling inside themselves.
export function BuildLog({ text }: { text: string | null }) {
  if (!text) return null;
  return <pre className="max-h-48 overflow-auto rounded-md bg-muted p-2 text-xs break-words whitespace-pre-wrap">{text}</pre>;
}

function Row({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return (
    <li className="flex flex-col gap-3 border-t py-3 first:border-t-0 sm:flex-row sm:items-center sm:justify-between">
      <div className="min-w-0 space-y-2">
        <p className="text-sm font-medium">{title}</p>
        {children}
      </div>
      {action}
    </li>
  );
}

export function FirmwareSources({ firmware, error, installed, disabled, busy, labels, onPick, onCheck }: Props) {
  if (error)
    return (
      <div className="space-y-2">
        <MessageText kind="failed">{error}</MessageText>
        <Button variant="outline" className="w-fit" onClick={onCheck}>
          Check again
        </Button>
      </div>
    );
  if (!firmware)
    // The same rows as below, so nothing jumps when the answer arrives.
    return (
      <ul>
        {[labels.update, labels.build].map((label, i) => (
          <Row
            key={label}
            title={i === 0 ? 'Latest release' : 'Code of this repository'}
            action={
              <Button variant="outline" className="invisible w-fit shrink-0" disabled tabIndex={-1} aria-hidden="true">
                {label}
              </Button>
            }
          >
            <p className="text-sm text-muted-foreground">Checking…</p>
          </Row>
        ))}
      </ul>
    );

  const { github, local } = firmware;
  const version = github.version;
  const githubText =
    github.state === 'ok'
      ? `Version ${version} from GitHub.`
      : github.state === 'none'
        ? 'Nothing has been published on GitHub yet.'
        : version
          ? `GitHub is not reachable. Version ${version} is already downloaded.`
          : 'GitHub is not reachable.';
  const githubLabel = version !== null && version === installed ? labels.reinstall : labels.update;

  return (
    <ul>
      <Row
        title="Latest release"
        action={
          version !== null && (
            <LoadingButton
              variant="outline"
              className="w-fit shrink-0"
              loading={busy === 'github'}
              loadingLabel={`${githubLabel} in progress`}
              disabled={disabled || busy !== null}
              onClick={() => onPick('github')}
            >
              {githubLabel}
            </LoadingButton>
          )
        }
      >
        <p className="text-sm text-muted-foreground">{githubText}</p>
      </Row>
      <Row
        title="Code of this repository"
        action={
          local.state !== 'off' && (
            <LoadingButton
              variant="outline"
              className="w-fit shrink-0"
              loading={busy === 'local'}
              loadingLabel={`${labels.build} in progress`}
              disabled={disabled || busy !== null}
              onClick={() => onPick('local')}
            >
              {labels.build}
            </LoadingButton>
          )
        }
      >
        {local.state === 'off' ? (
          <>
            <p className="text-sm text-muted-foreground">To use it, start the builder in the server folder. The first time it downloads 13 GB:</p>
            <code className="block rounded-md bg-muted px-2 py-1 text-xs break-all">docker compose --profile builder up -d</code>
            <Button variant="outline" size="sm" className="w-fit" onClick={onCheck}>
              Check again
            </Button>
          </>
        ) : (
          <p className="text-sm text-muted-foreground">Builds the firmware folder as it is now, then installs it. The first build takes a few minutes, the next ones about one.</p>
        )}
      </Row>
    </ul>
  );
}
