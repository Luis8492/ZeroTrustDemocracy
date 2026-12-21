import { openDB, type DBSchema, type IDBPDatabase } from 'idb';
import { planEvaluationMigration, type IdAliases } from './idAliases';
import type { EvaluationRecord, ThemeName } from './types';

interface ZTDDB extends DBSchema {
  evaluations: {
    key: number;
    value: EvaluationRecord;
  };
  settings: {
    key: string;
    value: unknown;
  };
}

const DB_NAME = 'EvalDB';
// v4: 過去のアップグレード途中の壊れた DB を回復させるため、
// 「必要なストアを冪等に揃える」処理に切り替えた。
const DB_VERSION = 4;

let dbPromise: Promise<IDBPDatabase<ZTDDB>> | null = null;

export function getDB(): Promise<IDBPDatabase<ZTDDB>> {
  if (!dbPromise) {
    dbPromise = openDB<ZTDDB>(DB_NAME, DB_VERSION, {
      upgrade(db, oldVersion) {
        // v3 でスキーマ変更（importance 追加）。v1〜v2 からの移行時のみ
        // 旧データを破棄する。store が無いケースもあるので存在チェック。
        if (
          oldVersion >= 1 &&
          oldVersion < 3 &&
          db.objectStoreNames.contains('evaluations')
        ) {
          db.deleteObjectStore('evaluations');
        }
        // 必須ストアを冪等に作成（途中で壊れた DB も自己修復する）。
        if (!db.objectStoreNames.contains('evaluations')) {
          db.createObjectStore('evaluations', { keyPath: 'QA_id' });
        }
        if (!db.objectStoreNames.contains('settings')) {
          db.createObjectStore('settings');
        }
      },
    });
  }
  return dbPromise;
}

// Reads of the evaluations wait for this while ratings are being moved off
// retired QA ids, so no page counts or lists a rating under an id that is no
// longer published (and then offers its QA again as unrated).
let evaluationsSettled: Promise<void> = Promise.resolve();

export function holdEvaluationReads(task: Promise<unknown>): void {
  const previous = evaluationsSettled;
  evaluationsSettled = previous.then(() => task).then(
    () => undefined,
    () => undefined,
  );
}

/**
 * Move ratings stored under retired QA ids to the QA that replaced them
 * (see planEvaluationMigration for which rating a QA keeps), in one
 * transaction. Returns how many retired ids were cleared.
 */
export async function applyIdAliases(
  aliases: IdAliases,
  liveIds: ReadonlySet<number>,
): Promise<number> {
  const db = await getDB();
  const tx = db.transaction('evaluations', 'readwrite');
  const records = await tx.store.getAll();
  const { put, remove } = planEvaluationMigration(records, aliases, liveIds);
  await Promise.all([
    ...remove.map((id) => tx.store.delete(id)),
    ...put.map((record) => tx.store.put(record)),
    tx.done,
  ]);
  return remove.length;
}

export async function saveEvaluation(record: EvaluationRecord): Promise<void> {
  const db = await getDB();
  await db.put('evaluations', record);
}

export async function listEvaluatedIDs(): Promise<number[]> {
  await evaluationsSettled;
  const db = await getDB();
  const all = await db.getAll('evaluations');
  return all.map((e) => e.QA_id);
}

export async function listEvaluations(): Promise<EvaluationRecord[]> {
  await evaluationsSettled;
  const db = await getDB();
  return db.getAll('evaluations');
}

export async function countEvaluations(): Promise<number> {
  await evaluationsSettled;
  const db = await getDB();
  return db.count('evaluations');
}

export async function clearEvaluations(): Promise<void> {
  const db = await getDB();
  await db.clear('evaluations');
}

export async function getSetting<T>(key: string, fallback: T): Promise<T> {
  const db = await getDB();
  const value = await db.get('settings', key);
  return (value as T) ?? fallback;
}

export async function setSetting(key: string, value: unknown): Promise<void> {
  const db = await getDB();
  await db.put('settings', value, key);
}

export async function getTheme(): Promise<ThemeName> {
  return getSetting<ThemeName>('theme', 'plain');
}

export async function setTheme(theme: ThemeName): Promise<void> {
  await setSetting('theme', theme);
}

export async function getOnboardingCompleted(): Promise<boolean> {
  return getSetting<boolean>('onboarding_completed', false);
}

export async function setOnboardingCompleted(value: boolean): Promise<void> {
  await setSetting('onboarding_completed', value);
}
