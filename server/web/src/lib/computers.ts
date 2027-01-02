import { api } from './api.ts';

export interface Computer {
  id: string;
  name: string;
  is_default: boolean;
  online: boolean;
  last_seen: string | null;
}

export interface ComputerList {
  available: boolean; // false: the server has no SECRET_KEY, so nobody can pair
  computers: Computer[];
}

export function getComputers() {
  return api.get<ComputerList>('/computers');
}

export function renameComputer(id: string, name: string) {
  return api.patch('/computers/' + encodeURIComponent(id), { name });
}

export function setDefaultComputer(id: string) {
  return api.patch('/computers/' + encodeURIComponent(id), { is_default: true });
}

export function removeComputer(id: string) {
  return api.del('/computers/' + encodeURIComponent(id));
}
