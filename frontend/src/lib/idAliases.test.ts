import { describe, expect, it } from 'vitest';
import { planEvaluationMigration, resolveAliasedId } from './idAliases';
import type { EvaluationRecord } from './types';

const rec = (QA_id: number, value: number, importance = 0): EvaluationRecord => ({
  QA_id,
  eval: value,
  importance,
});

describe('resolveAliasedId', () => {
  const live = new Set([10, 20]);

  it('maps a retired id to the published QA', () => {
    expect(resolveAliasedId(11, new Map([[11, 10]]), live)).toBe(10);
  });

  it('follows chains', () => {
    expect(resolveAliasedId(12, new Map([[12, 11], [11, 10]]), live)).toBe(10);
  });

  it('never redirects a published id', () => {
    expect(resolveAliasedId(20, new Map([[20, 10]]), live)).toBeUndefined();
  });

  it('gives up on aliases that reach no published QA', () => {
    expect(resolveAliasedId(30, new Map([[30, 31]]), live)).toBeUndefined();
    expect(resolveAliasedId(40, new Map([[40, 41], [41, 40]]), live)).toBeUndefined();
    expect(resolveAliasedId(50, new Map(), live)).toBeUndefined();
  });
});

describe('planEvaluationMigration', () => {
  const live = new Set([10, 20, 30]);
  const aliases = new Map([
    [11, 10],
    [12, 10],
    [21, 20],
    [31, 30],
    [32, 30],
  ]);

  it('moves a rating on a retired id to the kept QA', () => {
    expect(planEvaluationMigration([rec(21, 2, 1)], aliases, live)).toEqual({
      put: [rec(20, 2, 1)],
      remove: [21],
    });
  });

  it("keeps the kept QA's own rating over ratings on its retired ids", () => {
    expect(planEvaluationMigration([rec(11, 3), rec(10, -2)], aliases, live)).toEqual({
      put: [],
      remove: [11],
    });
  });

  it('moves the rating on the lowest retired id when several compete', () => {
    expect(planEvaluationMigration([rec(32, -1), rec(31, 2)], aliases, live)).toEqual({
      put: [rec(30, 2)],
      remove: [31, 32],
    });
  });

  it('leaves published and unknown ids alone', () => {
    expect(planEvaluationMigration([rec(20, 1), rec(99, 0)], aliases, live)).toEqual({
      put: [],
      remove: [],
    });
  });
});
