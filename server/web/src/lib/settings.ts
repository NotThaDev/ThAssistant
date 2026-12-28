import { api } from './api.ts';
import type { KeySource } from './status.ts';

export interface Preset {
  id: string;
  name: string;
  base_url: string;
  models: string[];
  needs_key: boolean;
  tested: boolean;
}

export interface WeatherCity {
  city: string;
  lat: number;
  lon: number;
}

export interface Settings {
  language: string;
  speech_language: string;
  llm: { base_url: string; model: string; key: { source: KeySource; last4: string | null } };
  weather: WeatherCity;
  presets: Preset[];
}

export interface SettingsUpdate {
  language?: string;
  speech_language?: string;
  llm?: { base_url: string; model: string; api_key?: string | null }; // null removes the saved key
  weather?: WeatherCity;
}

export interface ModelList {
  result: 'ok' | 'key_rejected' | 'unreachable';
  models: string[];
  key_sent: boolean;
}

export interface ConnectionResult {
  result: ModelList['result'] | 'model_not_found';
  key_sent: boolean;
}

export interface City {
  name: string;
  region: string | null;
  country: string | null;
  lat: number;
  lon: number;
}

export function getSettings() {
  return api.get<Settings>('/settings');
}

export function saveSettings(update: SettingsUpdate) {
  return api.put<Settings>('/settings', update);
}

export function testConnection(body: { base_url: string; model: string; api_key?: string }) {
  return api.post<ConnectionResult>('/settings/test', body);
}

export function listModels(body: { base_url: string; api_key?: string }) {
  return api.post<ModelList>('/models', body);
}

export function searchCities(q: string) {
  return api.get<City[]>('/cities?q=' + encodeURIComponent(q));
}
