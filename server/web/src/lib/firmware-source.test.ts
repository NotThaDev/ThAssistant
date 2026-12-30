import test from 'node:test';
import assert from 'node:assert/strict';
import { BuildError, prepare, type FirmwareState } from './firmware-source.ts';

const local = (over: Partial<FirmwareState['local']> = {}): FirmwareState['local'] => ({ version: null, state: 'idle', percent: 0, error: null, ...over });
const firmware = (over: Partial<FirmwareState> = {}): FirmwareState => ({ github: { state: 'ok', version: '1.0.0' }, local: local(), ...over });

// Answers the build request and then the states in turn (the last one repeats). Returns the calls made.
async function withServer(states: FirmwareState['local'][], body: () => Promise<void>): Promise<string[]> {
  const realFetch = globalThis.fetch;
  const calls: string[] = [];
  let i = 0;
  globalThis.fetch = async (url, init) => {
    calls.push(`${init?.method ?? 'GET'} ${String(url)}`);
    if (init?.method === 'POST') return new Response(null, { status: 202 });
    const current = states[Math.min(i++, states.length - 1)];
    return Response.json({ github: { state: 'ok', version: '1.0.0' }, local: current });
  };
  try {
    await body();
  } finally {
    globalThis.fetch = realFetch;
  }
  return calls;
}

test('github gives the version of the latest release without a build', async () => {
  const signal = new AbortController().signal;
  const calls = await withServer([], async () => {
    assert.equal(await prepare('github', firmware(), signal, () => {}, 0), '1.0.0');
  });
  assert.deepEqual(calls, []);
});

test('github without a version is unavailable', async () => {
  const signal = new AbortController().signal;
  await assert.rejects(prepare('github', firmware({ github: { state: 'unreachable', version: null } }), signal, () => {}, 0), {
    status: 503,
    code: 'github_unavailable',
  });
});

test('local waits for the build, reports its percentage and gives the built version', async () => {
  const percents: number[] = [];
  const signal = new AbortController().signal;
  await withServer([local({ state: 'building', percent: 42 }), local({ state: 'done', version: '1.0.1' })], async () => {
    assert.equal(await prepare('local', firmware(), signal, (p) => percents.push(p), 0), '1.0.1');
  });
  assert.deepEqual(percents, [42]);
});

test('local gives the error lines of a failed build', async () => {
  const signal = new AbortController().signal;
  await withServer([local({ state: 'failed', error: 'line 1\nline 2' })], async () => {
    await assert.rejects(prepare('local', firmware(), signal, () => {}, 0), (err: unknown) => err instanceof BuildError && err.message === 'line 1\nline 2');
  });
});

test('local treats a builder restarted during the build as a failure', async () => {
  const signal = new AbortController().signal;
  for (const state of ['idle', 'off'] as const) {
    await withServer([local({ state: 'building', percent: 10 }), local({ state })], async () => {
      await assert.rejects(prepare('local', firmware(), signal, () => {}, 0), BuildError);
    });
  }
});

test('abort stops the polling and rejects with the reason, without a further poll', async () => {
  const controller = new AbortController();
  let polls = 0;
  const calls = await withServer([local({ state: 'building', percent: 1 })], async () => {
    await assert.rejects(
      prepare('local', firmware(), controller.signal, () => {
        polls++;
        controller.abort(new Error('left the page'));
      }, 0),
      { message: 'left the page' },
    );
  });
  assert.equal(polls, 1);
  assert.equal(calls.filter((c) => c.startsWith('GET')).length, 1);
});
