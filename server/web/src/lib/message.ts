export type Kind = 'ok' | 'warning' | 'failed' | 'info';
export type Message = [kind: Kind | '', text: string]; // no kind: plain text
