// Ratings are stored by QA id. When the exporter retires an id (its QA was a
// duplicate of another and was removed), index.json#id_aliases maps it to the
// QA that was kept, and the ratings stored under it are moved there.
import type { EvaluationRecord } from './types';

/** Retired QA id → id of the QA that replaced it. */
export type IdAliases = ReadonlyMap<number, number>;

/**
 * The published QA a rating stored under `id` belongs to, or undefined when
 * `id` is not retired (or its aliases lead to no published QA). A published id
 * is never redirected, whatever the aliases say.
 */
export function resolveAliasedId(
  id: number,
  aliases: IdAliases,
  liveIds: ReadonlySet<number>,
): number | undefined {
  if (liveIds.has(id)) return undefined;
  const seen = new Set([id]);
  let target = aliases.get(id);
  while (target !== undefined && !liveIds.has(target) && !seen.has(target)) {
    seen.add(target);
    target = aliases.get(target);
  }
  return target !== undefined && liveIds.has(target) ? target : undefined;
}

export interface EvaluationMigration {
  /** Records to write under the id of the QA that was kept. */
  put: EvaluationRecord[];
  /** Retired ids whose records are deleted. */
  remove: number[];
}

/**
 * Plan how to move ratings off retired QA ids.
 *
 * One QA keeps one rating:
 * - if the kept QA already has its own rating, that rating stays as it is and
 *   ratings on its retired ids are dropped (existing ids are never rewritten);
 * - otherwise the rating on its lowest retired id moves to it and any others
 *   are dropped.
 *
 * Ratings whose id is neither published nor aliased are left alone.
 */
export function planEvaluationMigration(
  records: readonly EvaluationRecord[],
  aliases: IdAliases,
  liveIds: ReadonlySet<number>,
): EvaluationMigration {
  const rated = new Set(records.map((r) => r.QA_id));
  const put: EvaluationRecord[] = [];
  const remove: number[] = [];
  const byId = [...records].sort((a, b) => a.QA_id - b.QA_id);
  for (const record of byId) {
    const target = resolveAliasedId(record.QA_id, aliases, liveIds);
    if (target === undefined) continue;
    remove.push(record.QA_id);
    if (rated.has(target)) continue;
    rated.add(target);
    put.push({ ...record, QA_id: target });
  }
  return { put, remove };
}
