import { writable, type Writable } from 'svelte/store';
import { fetchIdMapping } from './api';
import {
  applyIdAliases,
  countEvaluations,
  getTheme,
  holdEvaluationReads,
  setTheme as persistTheme,
} from './db';
import type { ThemeName } from './types';

export const theme: Writable<ThemeName> = writable<ThemeName>('plain');
export const evaluatedCount: Writable<number> = writable<number>(0);

let themeInitialized = false;

export async function initStores(): Promise<void> {
  if (!themeInitialized) {
    const saved = await getTheme();
    theme.set(saved);
    applyTheme(saved);
    theme.subscribe((value) => {
      applyTheme(value);
      void persistTheme(value);
    });
    themeInitialized = true;
  }
  void syncEvaluationIds();
  await refreshEvaluatedCount();
}

/**
 * Move ratings stored under QA ids the data no longer publishes to the QA
 * that replaced them (index.json#id_aliases). Evaluation reads wait until it
 * is done. Never rejects: if the index cannot be loaded, nothing moves.
 */
export function syncEvaluationIds(): Promise<number> {
  const task = fetchIdMapping()
    .then(({ aliases, liveIds }) => (aliases.size ? applyIdAliases(aliases, liveIds) : 0))
    .catch((e: unknown) => {
      console.warn('QA id alias migration failed:', e);
      return 0;
    });
  holdEvaluationReads(task);
  return task;
}

export async function refreshEvaluatedCount(): Promise<void> {
  evaluatedCount.set(await countEvaluations());
}

function applyTheme(value: ThemeName): void {
  document.documentElement.setAttribute('data-theme', value);
}
