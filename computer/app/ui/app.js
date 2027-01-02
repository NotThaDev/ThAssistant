// Draws the view that src/main.rs sends. The app decides everything else.
const { invoke } = window.__TAURI__.core;
const { listen } = window.__TAURI__.event;
const $ = (id) => document.getElementById(id);
const BUSY = { connecting: 'Connecting…', checking: 'Checking…' };
let shown = '';

function draw({ step, message, server }) {
  const changed = step !== shown;
  shown = step;
  for (const part of document.querySelectorAll('[data-steps]')) {
    part.hidden = !part.dataset.steps.split(' ').includes(step);
    const button = part.querySelector('form button');
    if (button) {
      button.dataset.label ??= button.textContent;
      button.textContent = BUSY[step] ?? button.dataset.label;
      button.disabled = step in BUSY;
    }
  }
  $('error').textContent = step === 'done' || !message ? '' : '⚠ ' + message;
  $('paired').textContent = message;
  if (!changed) return;
  if (step === 'address') {
    $('server').value = server;
    $('server').select();
  } else if (step === 'code') {
    $('code').value = '';
    $('code').focus();
  } else if (step === 'done') {
    $('done').focus();
  }
}

$('address').addEventListener('submit', (event) => {
  event.preventDefault();
  const server = $('server').value.trim();
  if (server) invoke('connect', { server });
});
$('code').addEventListener('input', () => {
  $('code').value = $('code').value.replace(/\D/g, '').slice(0, 8);
});
$('pairing').addEventListener('submit', (event) => {
  event.preventDefault();
  if ($('code').value.length === 8) invoke('send_code', { code: $('code').value });
});
$('done').addEventListener('click', () => invoke('done'));

await listen('view', (event) => draw(event.payload));
draw(await invoke('view'));
