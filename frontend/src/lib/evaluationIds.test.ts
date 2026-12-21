// Ratings stored under a retired QA id must count as ratings of the QA that
// replaced it: shown in the statistics and never offered again as unrated.
import 'fake-indexeddb/auto';
import { IDBFactory } from 'fake-indexeddb';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const INDEX = {
  municipality: 'test',
  generated_at: '2026-12-21T00:00:00+00:00',
  qa_count: 2,
  meeting_count: 1,
  qas: [
    { id: 10, uuid: 'u10', questioner: '議員A', questioner_party: 'A党', file_name: 'm1', committee_date: 'd', committee_name: 'n' },
    { id: 20, uuid: 'u20', questioner: '議員B', questioner_party: 'B党', file_name: 'm1', committee_date: 'd', committee_name: 'n' },
  ],
  // 11 and 12 were copies of 10, 21 a copy of 20.
  id_aliases: { '11': 10, '12': 10, '21': 20 },
};

const MEETING = {
  file_name: 'm1',
  committee_date: 'd',
  committee_name: 'n',
  qas: INDEX.qas.map((q) => ({
    id: q.id,
    uuid: q.uuid,
    questioner: q.questioner,
    questioner_party: q.questioner_party,
    topic_intro: [],
    QA: [{ mark: '◆', role: '委員', comment: `質問${q.id}` }],
    eval_target: '◆',
  })),
};

function serve(index: unknown) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string) => {
      const body = url.endsWith('/index.json') ? index : url.includes('/meetings/m1.json') ? MEETING : null;
      return body
        ? new Response(JSON.stringify(body), { status: 200 })
        : new Response('not found', { status: 404 });
    }),
  );
}

// db.ts and api.ts cache the open DB and the index, so each test gets fresh
// modules and a fresh IndexedDB.
async function load() {
  return {
    db: await import('./db'),
    api: await import('./api'),
    stores: await import('./stores'),
  };
}

beforeEach(() => {
  vi.resetModules();
  globalThis.indexedDB = new IDBFactory();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('syncEvaluationIds', () => {
  it('moves ratings on retired ids to the kept QA', async () => {
    serve(INDEX);
    const { db, api, stores } = await load();
    await db.saveEvaluation({ QA_id: 11, eval: 2, importance: 1 });
    await db.saveEvaluation({ QA_id: 12, eval: -3, importance: 0 });
    await db.saveEvaluation({ QA_id: 21, eval: 1, importance: 3 });
    await db.saveEvaluation({ QA_id: 20, eval: -1, importance: 2 });
    await db.saveEvaluation({ QA_id: 99, eval: 0, importance: 0 });

    expect(await stores.syncEvaluationIds()).toBe(3);

    // 10 takes the rating of its lowest retired id; 20 keeps its own; 99 is
    // neither published nor aliased and stays as it was.
    expect(await db.listEvaluations()).toEqual([
      { QA_id: 10, eval: 2, importance: 1 },
      { QA_id: 20, eval: -1, importance: 2 },
      { QA_id: 99, eval: 0, importance: 0 },
    ]);
    expect(await db.countEvaluations()).toBe(3);

    // Statistics see both QAs …
    const ids = await db.listEvaluatedIDs();
    expect((await api.fetchMetaData(ids)).map((m) => m.id)).toEqual([10, 20]);
    // … and neither is offered again.
    expect(await api.fetchNextQA(ids)).toEqual({ message: '全て評価済みです' });

    // Running again changes nothing.
    expect(await stores.syncEvaluationIds()).toBe(0);
  });

  it('makes reads wait for the migration', async () => {
    serve(INDEX);
    const { db, stores } = await load();
    await db.saveEvaluation({ QA_id: 11, eval: 2, importance: 1 });

    void stores.syncEvaluationIds();

    expect(await db.listEvaluatedIDs()).toEqual([10]);
  });

  it('leaves ratings alone when the index has no aliases', async () => {
    serve({ ...INDEX, id_aliases: undefined });
    const { db, stores } = await load();
    await db.saveEvaluation({ QA_id: 11, eval: 2, importance: 1 });

    expect(await stores.syncEvaluationIds()).toBe(0);
    expect(await db.listEvaluatedIDs()).toEqual([11]);
  });

  it('does not block reads when the index cannot be loaded', async () => {
    serve(null);
    vi.spyOn(console, 'warn').mockImplementation(() => {});
    const { db, stores } = await load();
    await db.saveEvaluation({ QA_id: 11, eval: 2, importance: 1 });

    expect(await stores.syncEvaluationIds()).toBe(0);
    expect(await db.listEvaluatedIDs()).toEqual([11]);
  });
});
