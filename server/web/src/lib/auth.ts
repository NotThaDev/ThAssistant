import { api } from './api.ts';

export function signIn(password: string) {
  return api.post('/login', { password });
}

export function signOut() {
  return api.post('/logout');
}

export async function setupNeeded(): Promise<boolean> {
  return (await api.get<{ needed: boolean }>('/setup')).needed;
}

export function choosePassword(password: string, network: boolean) {
  return api.post('/setup', { password, network });
}
