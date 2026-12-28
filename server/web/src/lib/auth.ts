import { api } from './api.ts';

export function signIn(password: string) {
  return api.post('/login', { password });
}

export function signOut() {
  return api.post('/logout');
}
