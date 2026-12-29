import { HttpErrorResponse } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { of, throwError } from 'rxjs';
import { Api } from './api';
import { LabelDef, Project, ReadJob } from './models';
import { Store } from './store';

const label = (over: Partial<LabelDef>): LabelDef => ({
  type: 'wall', wall_kind: null, material: null, thickness_mm: null, height_mm: null, width_mm: null, assumed: [], ...over,
});
const project = (): Project => ({
  extraction: {
    scale_note: '', warnings: [],
    walls: [{ label: 'W1', length_mm: 5000, source_text: '5000', confidence: 0.9, sheet: 'a.png' }],
    openings: [], slabs: [],
  },
  labels: { W1: label({ wall_kind: 'external', thickness_mm: 230, height_mm: 3000, assumed: ['thickness_mm', 'height_mm'] }) },
  sheets: [{ name: 'a.png', ok: true, error: '', kind: 'floor_plan', summary: '', steps: [], image: '' }],
});
const job = (over: Partial<ReadJob>): ReadJob => ({ status: 'done', sheets: [], project: project(), error: '', ...over });

describe('Store', () => {
  const api = {
    defaults: vi.fn(() => of({ rates: { brick_per_nos: 8 }, norms: {} })),
    read: vi.fn(() => of({ job_id: 'j1' })),
    job: vi.fn(() => of(job({}))),
    quantities: vi.fn(() => of({ items: [], breakdown: {}, total_cost: 1 })),
  };
  let store: Store;

  beforeEach(() => {
    vi.useFakeTimers();
    api.job.mockReset().mockImplementation(() => of(job({})));
    api.quantities.mockClear();
    TestBed.configureTestingModule({ providers: [{ provide: Api, useValue: api }] });
    store = TestBed.inject(Store);
    store.files.set([new File(['x'], 'a.png')]);
  });
  afterEach(() => vi.useRealTimers());

  async function settle(ms = 300): Promise<void> {
    TestBed.tick();
    await vi.advanceTimersByTimeAsync(ms);
  }

  it('prices only after Calculate, and again after an edit', async () => {
    await store.read();
    await settle();
    expect(api.quantities).not.toHaveBeenCalled();

    store.priced.set(true);
    await settle();
    expect(api.quantities).toHaveBeenCalledTimes(1);

    store.updateRow('walls', store.walls()[0].id, { length_mm: 7000 });
    await settle();
    expect(api.quantities).toHaveBeenCalledTimes(2);
    expect(store.payload()!.extraction.walls).toEqual([
      { label: 'W1', length_mm: 7000, source_text: '5000', confidence: 0.9, sheet: 'a.png' },
    ]);
  });

  it('counts empty numbers as 0', async () => {
    await store.read();
    store.priced.set(true);
    store.setRate('brick_per_nos', null);
    store.updateRow('walls', store.walls()[0].id, { length_mm: null });
    expect(store.payload()!.rates).toEqual({ brick_per_nos: 0 });
    expect(store.payload()!.extraction.walls[0].length_mm).toBe(0);
  });

  it('removes the standard-size mark from a size the user edits', async () => {
    await store.read();
    store.updateLabel('W1', { height_mm: 2800 });
    expect(store.labels()['W1'].height_mm).toBe(2800);
    expect(store.labels()['W1'].assumed).toEqual(['thickness_mm']);
  });

  it('marks rows added by hand and gives them the selected sheet', async () => {
    await store.read();
    store.addRow('walls');
    store.priced.set(true);
    expect(store.payload()!.extraction.walls[1]).toEqual({
      label: 'W1', length_mm: 0, source_text: '(added by hand)', confidence: 1, sheet: 'a.png',
    });
  });

  it('leaves out rows without a tag', async () => {
    await store.read();
    store.addRow('slabs'); // there is no slab tag to choose
    store.priced.set(true);
    expect(store.payload()!.extraction.slabs).toEqual([]);
  });

  it('clears old edits when new drawings are read', async () => {
    await store.read();
    store.priced.set(true);
    store.addRow('walls');
    await store.read();
    expect(store.walls().length).toBe(1);
    expect(store.priced()).toBe(false);
  });

  it('keeps asking while the job runs, and survives a lost connection', async () => {
    api.job
      .mockImplementationOnce(() => of(job({ status: 'running', project: null })))
      .mockImplementationOnce(() => throwError(() => new HttpErrorResponse({ status: 0 })));
    const reading = store.read();
    await vi.advanceTimersByTimeAsync(2000);
    await reading;
    expect(api.job).toHaveBeenCalledTimes(3);
    expect(store.project()).not.toBeNull();
    expect(store.readError()).toBe('');
  });

  it('keeps the earlier project when a new reading fails', async () => {
    await store.read();
    api.job.mockImplementation(() => of(job({ status: 'failed', project: null, error: 'No sheet could be read.' })));
    await store.read();
    expect(store.readError()).toBe('No sheet could be read.');
    expect(store.project()).not.toBeNull();
    expect(store.reading()).toBe(false);
  });
});
