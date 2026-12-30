import { HttpErrorResponse } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { of, throwError } from 'rxjs';
import { Api } from './api';
import { LabelDef, ModuleChoice, Project, QuantitiesRequest, ReadJob, SheetProgress } from './models';
import { Chosen, Store } from './store';

const chosen = (name: string, over: Partial<Chosen> = {}): Chosen => ({
  file: new File(['x'], name), total: null, checking: false, pages: null, error: '', ...over,
});
const label = (over: Partial<LabelDef>): LabelDef => ({
  type: 'wall', wall_kind: null, material: null, thickness_mm: null, height_mm: null, width_mm: null, assumed: [], ...over,
});
const W1 = label({ wall_kind: 'external', thickness_mm: 230, height_mm: 3000, assumed: ['thickness_mm', 'height_mm'] });
const WORK: ModuleChoice[] = [
  { name: 'brickwork', use: true, reason: 'W1 was read.', chosen_by: 'gemma' },
  { name: 'column', use: false, reason: 'No columns were read.', chosen_by: 'rule' },
  { name: 'plaster', use: true, reason: 'It is a house.', chosen_by: 'gemma' },
];
/** "set.pdf p2" is page 2 of a PDF with 4 pages. */
const sheetOf = (name: string) => {
  const [file, page] = name.split(' p');
  return { id: name, name, file, page: page ? Number(page) : null, pages: page ? 4 : null };
};
const project = (...names: string[]): Project => ({
  extraction: {
    scale_note: '', warnings: [], openings: [], slabs: [], columns: [], rooms: [],
    walls: names.map((sheet) => ({ label: 'W1', length_mm: 5000, source_text: '5000', confidence: 0.9, sheet })),
  },
  file_labels: Object.fromEntries(names.map((name) => [sheetOf(name).file, { W1 }])),
  sheets: names.map((name) => ({ ...sheetOf(name), kind: 'floor_plan', summary: '', steps: [], work: WORK, floor_level: 'unknown', electrical_points: null, image: '' })),
});
const progress = (name: string, state: SheetProgress['state'], error = ''): SheetProgress => ({
  ...sheetOf(name), state, percent: 0, activity: '', error, found: { tags: 0, walls: 0, openings: 0, slabs: 0 },
});
/** A queue where `read` drawings are done and `open` ones are not. */
const job = (read: string[], open: string[] = [], over: Partial<Project> = {}): ReadJob => ({
  status: open.length ? 'running' : 'done',
  sheets: [...read.map((n) => progress(n, 'done')), ...open.map((n) => progress(n, 'reading'))],
  project: read.length ? { ...project(...read), ...over } : null,
});

describe('Store', () => {
  const api = {
    defaults: vi.fn(() => of({
      rates: { brick_per_nos: 8 }, norms: {}, assumptions: { plaster_mm: 12, wall_finish: 'paint' },
      standard_sizes: { column: { width_mm: 230, thickness_mm: 300, height_mm: 3000 } },
    })),
    pdfPages: vi.fn(() => of({ pages: 4 })),
    read: vi.fn((..._: unknown[]) => of({ job_id: 'j1' })),
    job: vi.fn(() => of(job(['a.png']))),
    removeSheet: vi.fn((..._: unknown[]) => of(job([]))),
    /** One rupee for every millimetre of wall. */
    quantities: vi.fn((request: QuantitiesRequest) => of({
      items: [], works: [], breakdown: {}, total_cost: request.extraction.walls.reduce((sum, w) => sum + w.length_mm!, 0) + 0.1,
    })),
  };
  let store: Store;

  beforeEach(() => {
    vi.useFakeTimers();
    api.job.mockReset().mockImplementation(() => of(job(['a.png'])));
    api.read.mockClear();
    api.quantities.mockClear();
    TestBed.configureTestingModule({ providers: [{ provide: Api, useValue: api }] });
    store = TestBed.inject(Store);
    store.files.set([chosen('a.png')]);
  });
  afterEach(() => {
    api.job.mockImplementation(() => of(job([])));
    vi.useRealTimers();
  });

  const requestOf = (name: string) => store.payloads().find((p) => p.name === name)!.request;
  const priced = () => store.payloads().map((p) => p.name);

  async function settle(ms = 300): Promise<void> {
    TestBed.tick();
    await vi.advanceTimersByTimeAsync(ms);
  }

  it('prices only after the drawing is accepted, and again after an edit', async () => {
    await store.read();
    await settle();
    expect(api.quantities).not.toHaveBeenCalled();

    store.accept();
    await settle();
    expect(api.quantities).toHaveBeenCalledTimes(1);

    store.updateRow('walls', store.walls()[0].id, { length_mm: 7000 });
    await settle();
    expect(api.quantities).toHaveBeenCalledTimes(2);
    expect(requestOf('a.png').extraction.walls).toEqual([
      { label: 'W1', length_mm: 7000, source_text: '5000', confidence: 0.9, sheet: 'a.png' },
    ]);
  });

  it('counts empty numbers as 0', async () => {
    await store.read();
    store.accept();
    store.setRate('brick_per_nos', null);
    store.updateRow('walls', store.walls()[0].id, { length_mm: null });
    expect(requestOf('a.png').rates).toEqual({ brick_per_nos: 0 });
    expect(requestOf('a.png').extraction.walls[0].length_mm).toBe(0);
  });

  it('removes the standard-size mark from a size the user edits', async () => {
    await store.read();
    store.updateLabel('W1', { height_mm: 2800 });
    expect(store.labels()['W1'].height_mm).toBe(2800);
    expect(store.labels()['W1'].assumed).toEqual(['thickness_mm']);
  });

  it('marks rows added by hand and gives them the drawing on show', async () => {
    await store.read();
    store.addRow('walls');
    store.accept();
    expect(requestOf('a.png').extraction.walls[1]).toEqual({
      label: 'W1', length_mm: 0, source_text: '(added by hand)', confidence: 1, sheet: 'a.png',
    });
  });

  it('leaves out rows without a tag', async () => {
    await store.read();
    store.addRow('slabs'); // there is no slab tag to choose
    store.accept();
    expect(requestOf('a.png').extraction.slabs).toEqual([]);
  });

  it('opens a tab as soon as a drawing is read, and keeps the edits when the next one arrives', async () => {
    api.job.mockImplementation(() => of(job(['b.png'], ['a.png'])));
    await store.read();
    expect(store.sheets().map((s) => s.name)).toEqual(['b.png']);
    expect(store.selected()).toBe('b.png');
    expect(store.reading()).toBe(true);
    store.updateRow('walls', store.walls()[0].id, { length_mm: 7000 });
    store.updateLabel('W1', { height_mm: 2800 });

    // another page of the same file could give W1 a thickness
    api.job.mockImplementation(() => of(job(['b.png', 'a.png'], [], {
      file_labels: { 'b.png': { W1: { ...W1, thickness_mm: 200, assumed: ['height_mm'] } }, 'a.png': { W1 } },
    })));
    await settle(1100);
    expect(store.sheets().map((s) => s.name)).toEqual(['b.png', 'a.png']);
    expect(store.selected()).toBe('b.png');
    expect(store.pending()).toEqual(['b.png', 'a.png']);
    expect(store.walls().map((w) => [w.sheet, w.length_mm])).toEqual([['b.png', 7000], ['a.png', 5000]]);
    expect(store.labels()['W1']).toMatchObject({ height_mm: 2800, thickness_mm: 200, assumed: [] });
    expect(store.reading()).toBe(false);
  });

  it('does not price again just because the queue moves on', async () => {
    api.job.mockImplementation(() => of(job(['a.png'], ['b.png'])));
    await store.read();
    store.accept();
    await settle(5000);
    expect(api.quantities).toHaveBeenCalledTimes(1);
  });

  it('takes every read drawing into the total at once, and later ones only when accepted', async () => {
    api.job.mockImplementation(() => of(job(['a.png', 'b.png'], ['c.png'])));
    await store.read();
    store.confirm();
    expect([store.ratesAsked(), priced()]).toEqual(['open', []]); // first the rates
    store.accept();
    expect([store.ratesAsked(), priced(), store.bill()]).toEqual(['done', ['a.png', 'b.png'], 'all']);

    api.job.mockImplementation(() => of(job(['a.png', 'b.png', 'c.png'])));
    await settle(1500);
    expect([store.pending(), priced()]).toEqual([['c.png'], ['a.png', 'b.png']]);
    expect(store.notices().map((n) => n.text)).toContain('c.png has been read. Press “Update total BOQ” to add it.');

    store.checkPending(); // shows the plan, and does not add it yet
    expect([store.selected(), store.plansRequested(), priced()]).toEqual(['c.png', true, ['a.png', 'b.png']]);
    store.showBillFor({ file: 'a.png', page: null });
    store.confirm(); // the rates are not asked again
    expect([priced(), store.pending()]).toEqual([['a.png', 'b.png', 'c.png'], []]);
    await settle();
    expect(store.boq()!.total_cost).toBe(15000.3);
    expect(store.notices().at(-1)!.text).toBe('1 drawing was added to the total. The cost of all 3 drawings is now ₹15,000.30.');
  });

  it('uses a changed rate in every bill, and says so when the cost has followed', async () => {
    api.job.mockImplementation(() => of(job(['a.png', 'b.png'])));
    await store.read();
    store.accept();
    await settle();
    store.showBillFor({ file: 'b.png', page: null });
    store.setRate('brick_per_nos', 12);
    expect(requestOf('b.png').rates).toEqual({ brick_per_nos: 12 });
    expect(store.notices().some((n) => n.key === 'rate')).toBe(false);
    await settle();
    expect(store.notices().find((n) => n.key === 'rate')!.text).toBe('The rate for bricks is ₹12.00 in every bill. The cost of b.png is now ₹5,000.10.');
    store.showBillFor('all');
    expect(store.payloads().map((p) => p.request.rates)).toEqual([{ brick_per_nos: 12 }, { brick_per_nos: 12 }]);
  });

  it('says when the cost could not follow a change', async () => {
    await store.read();
    store.accept();
    await settle();
    api.quantities.mockImplementationOnce(() => throwError(() => new HttpErrorResponse({ status: 0 })));
    store.removeRow('walls', store.walls()[0].id);
    store.addRow('walls');
    await settle();
    expect(store.notices().at(-1)).toMatchObject({ key: 'edit', kind: 'problem' });
  });

  it('counts new drawings with unsure values, and names a drawing that failed', async () => {
    const unsure = project('a.png');
    unsure.extraction.walls[0].confidence = 0.4;
    api.job.mockImplementation(() => of({ ...job(['a.png']), project: unsure, sheets: [progress('a.png', 'done'), progress('b.png', 'failed', 'Gemma is busy.')] }));
    await store.read();
    expect(store.pendingUnsure()).toBe(1);
    expect(store.notices().filter((n) => n.kind === 'problem').map((n) => n.text)).toEqual(['b.png could not be read. Gemma is busy.']);
    await settle(13000);
    expect(store.notices()).toEqual([]);
  });

  it('has a bill for a whole PDF and for each of its pages', async () => {
    api.job.mockImplementation(() => of(job(['set.pdf p1', 'set.pdf p3', 'a.png'])));
    await store.read();
    store.accept();
    expect(store.billFiles().map((f) => [f.file, f.pages, f.calculated.length])).toEqual([['set.pdf', 4, 2], ['a.png', null, 1]]);
    store.showBillFor({ file: 'set.pdf', page: null });
    expect(priced()).toEqual(['set.pdf p1', 'set.pdf p3']);
    await settle();
    expect(store.boqName()).toBe('set.pdf (2 pages)');
    store.showBillFor({ file: 'set.pdf', page: 3 });
    expect(priced()).toEqual(['set.pdf p3']);
    await settle();
    expect(store.boqName()).toBe('set.pdf, page 3');
  });

  it('sends the chosen PDF pages, and nothing while they are wrong', async () => {
    store.files.set([]);
    store.choose([new File(['x'], 'set.pdf'), new File(['x'], 'a.png')]);
    const [pdf] = store.files();
    expect(pdf.total).toBe(4);
    store.updateChosen(pdf.file, { pages: '2, 9' });
    expect(store.filesProblem()).not.toBe('');
    store.updateChosen(pdf.file, { pages: '4, 2' });
    expect(store.filesProblem()).toBe('');
    await store.read();
    expect(api.read.mock.calls[0][1]).toEqual([[2, 4], []]);
  });

  it('names a damaged PDF, and limits the number of drawings', () => {
    api.pdfPages.mockImplementationOnce(() => throwError(() => new HttpErrorResponse({ status: 400, error: { detail: "It can't be opened." } })));
    store.files.set([]);
    store.choose([new File(['x'], 'bad.pdf')]);
    expect(store.files()[0].error).toBe("It can't be opened.");
    expect(store.filesProblem()).not.toBe('');
    store.files.set([chosen('long.pdf', { total: 31 })]);
    expect(store.filesProblem()).toContain('31 drawings');
    store.files.set([chosen('long.pdf', { total: 31, pages: '31' })]);
    expect(store.filesProblem()).toBe('');
  });

  it('starts a new calculation without the old drawings, but with the rates', async () => {
    await store.read();
    store.setRate('brick_per_nos', 12);
    store.updateLabel('W1', { height_mm: 2800 });
    store.accept();
    expect(store.finished()).toBe(true);
    store.startNew();
    expect([store.project(), store.job(), store.walls(), store.payloads()]).toEqual([null, null, [], []]);
    expect(store.rates()).toEqual({ brick_per_nos: 12 });
    store.files.set([chosen('a.png')]);
    await store.read();
    expect(api.read.mock.calls.at(-1)![3]).toBe('');
    expect(store.pending()).toEqual(['a.png']);
    expect(store.labels()['W1'].height_mm).toBe(3000);
  });

  it('removes a drawing that is being read, even if a late answer still has it', async () => {
    api.job.mockImplementation(() => of(job(['a.png'], ['b.png', 'c.png'])));
    await store.read();
    api.removeSheet.mockImplementationOnce(() => of(job(['a.png'], ['c.png'])));
    await store.remove(store.job()!.sheets[1]);
    expect(api.removeSheet).toHaveBeenCalledWith('j1', 'b.png');
    await settle(1100);
    expect(store.job()!.sheets.map((s) => s.name)).toEqual(['a.png', 'c.png']);
  });

  it('closes the tab of a removed drawing and shows the next one', async () => {
    api.job.mockImplementation(() => of(job(['a.png', 'b.png'])));
    await store.read();
    api.removeSheet.mockImplementationOnce(() => of(job(['b.png'])));
    await store.remove(store.job()!.sheets[0]);
    expect(store.selected()).toBe('b.png');
    expect(store.walls().map((w) => w.sheet)).toEqual(['b.png']);
    api.removeSheet.mockImplementationOnce(() => of(job([])));
    await store.remove(store.job()!.sheets[0]);
    expect(store.project()).toBeNull();
  });

  it('keeps a drawing and its edits when it could not be removed', async () => {
    await store.read();
    store.updateRow('walls', store.walls()[0].id, { length_mm: 7000 });
    api.removeSheet.mockImplementationOnce(() => throwError(() => new HttpErrorResponse({ status: 0 })));
    await store.remove(store.job()!.sheets[0]);
    expect(store.readError()).toContain('a.png was not removed');
    expect(store.walls()[0].length_mm).toBe(7000);
  });

  it('adds later drawings to the same queue', async () => {
    await store.read();
    expect(store.files()).toEqual([]);
    store.files.set([chosen('b.png')]);
    await store.read();
    expect(api.read.mock.calls.map((c) => c[3])).toEqual(['', 'j1']);
  });

  it('keeps asking when the connection is lost, and says so', async () => {
    api.job.mockImplementation(() => of(job([], ['a.png'])));
    await store.read();
    api.job.mockImplementation(() => throwError(() => new HttpErrorResponse({ status: 0 })));
    await settle(6000);
    expect(store.readError()).toContain("can't be reached");
    api.job.mockImplementation(() => of(job(['a.png'])));
    await settle(1100);
    expect(store.readError()).toBe('');
    expect(store.project()).not.toBeNull();
  });

  it('keeps what was read when the server has lost the job', async () => {
    api.job.mockImplementation(() => of(job(['a.png'], ['b.png'])));
    await store.read();
    api.job.mockImplementation(() => throwError(() => new HttpErrorResponse({ status: 404, error: { detail: 'Gone.' } })));
    await settle(1100);
    expect(store.readError()).toBe('Gone.');
    expect(store.reading()).toBe(false);
    expect(store.sheets().length).toBe(1);
  });

  it('has a combined bill that is exactly the sum of the drawings', async () => {
    api.job.mockImplementation(() => of(job(['a.png', 'b.png', 'c.png'], ['d.png'])));
    await store.read();
    store.accept();
    store.updateRow('walls', store.walls()[1].id, { length_mm: 7000 });
    store.showBillFor('all');
    await settle();
    expect(store.bills().map((b) => [b.name, b.boq.total_cost])).toEqual([['a.png', 5000.1], ['b.png', 7000.1], ['c.png', 5000.1]]);
    expect(store.boq()!.total_cost).toBe(17000.3);
    expect([store.pricedSheets().length, store.billable()]).toEqual([3, 4]);

    api.quantities.mockClear();
    store.updateRow('walls', store.walls()[0].id, { length_mm: 6000 });
    await settle();
    expect(api.quantities).toHaveBeenCalledTimes(1); // only the changed drawing is priced again
    expect(store.boq()!.total_cost).toBe(18000.3);
  });

  it('leaves out a module the user switches off, also after another drawing arrives', async () => {
    api.job.mockImplementation(() => of(job(['a.png'], ['b.png'])));
    await store.read();
    store.accept();
    expect(requestOf('a.png').modules).toEqual(['brickwork', 'plaster']);
    store.setModule('plaster', false);
    expect(requestOf('a.png').modules).toEqual(['brickwork']);
    expect(store.work()[2]).toMatchObject({ use: false, chosen_by: 'user' });

    api.job.mockImplementation(() => of(job(['a.png', 'b.png'])));
    await settle(1100);
    expect(requestOf('a.png').modules).toEqual(['brickwork']);
    store.select('b.png');
    store.accept();
    expect(requestOf('b.png').modules).toEqual(['brickwork', 'plaster']);
    store.select('a.png');
    store.setModule('plaster', true);
    expect(store.work()[2].chosen_by).toBe('gemma');
  });

  it('gives the first column a tag, and includes the work', async () => {
    await store.read();
    store.accept();
    store.addRow('columns');
    expect(requestOf('a.png').extraction.columns).toMatchObject([{ label: 'C1', count: 1 }]);
    expect(requestOf('a.png').labels['C1']).toMatchObject({ type: 'column', width_mm: 230, assumed: ['width_mm', 'thickness_mm', 'height_mm'] });
    expect(requestOf('a.png').modules).toContain('column');
  });

  it('keeps the tags of two files apart', async () => {
    api.job.mockImplementation(() => of(job(['a.png', 'b.png'])));
    await store.read();
    store.updateLabel('W1', { thickness_mm: 115 });
    store.accept();
    store.select('b.png');
    expect(store.labels()['W1'].thickness_mm).toBe(230);
    expect([requestOf('b.png').labels['W1'].thickness_mm]).toEqual([230]);
    store.showBillFor('all');
    expect(requestOf('a.png').labels['W1'].thickness_mm).toBe(115);
  });

  it('uses the default for an assumed size that is empty', async () => {
    await store.read();
    store.accept();
    store.setAssumption('plaster_mm', null);
    store.setAssumption('wall_finish', 'whitewash');
    expect(requestOf('a.png').assumptions).toEqual({ plaster_mm: 12, wall_finish: 'whitewash' });
  });

  it('has no bill for a schedule', async () => {
    await store.read();
    store.accept();
    store.removeRow('walls', store.walls()[0].id);
    expect([store.payloads(), store.pricedSheets(), store.billable()]).toEqual([[], [], 0]);
  });
});
