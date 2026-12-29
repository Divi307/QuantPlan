import { HttpErrorResponse } from '@angular/common/http';
import { Service, computed, inject, signal } from '@angular/core';
import { toObservable } from '@angular/core/rxjs-interop';
import { catchError, debounceTime, firstValueFrom, forkJoin, map, Observable, of, switchMap, tap } from 'rxjs';
import { Api, messageOf } from './api';
import { addBills } from './bills';
import {
  Assumptions, Boq, ColumnItem, LabelDef, LabelType, Labels, ModuleChoice, ModuleName, Norms, OpeningItem, Project,
  QuantitiesRequest, Rates, ReadJob, RoomItem, Sheet, SheetProgress, SizeField, SlabItem, WallItem,
} from './models';
import { PageChoice, parsePages } from './pages';

export type Row<T> = T & { id: number };
export type RowKind = 'walls' | 'openings' | 'slabs' | 'columns' | 'rooms';
type LabelChange = Partial<Pick<LabelDef, 'type' | 'wall_kind' | SizeField>>;

/** How far the user is with one drawing. */
interface Tab {
  /** The readings were checked against the drawing. */
  confirmed: boolean;
  /** The slide on show: 0 for the readings, 1 for the rates. */
  step: number;
  /** Calculate was pressed. */
  priced: boolean;
}
/** A file that is chosen, but not sent to Gemma yet. */
export interface Chosen {
  file: File;
  /** The number of pages of a PDF; null for a picture, or when it isn't known. */
  total: number | null;
  /** The number of pages is being looked up. */
  checking: boolean;
  /** The pages to read, as typed; null for all. */
  pages: string | null;
  /** Why this file can't be used. */
  error: string;
}

/** What the bill is for: every calculated drawing, or one file, or one page of it. */
export type BillChoice = 'all' | { file: string; page: number | null };

/** The price of one drawing. */
export interface Bill {
  name: string;
  boq: Boq;
}
/** A module of a drawing, as Gemma, a rule or the user wants it. */
export type Module = Omit<ModuleChoice, 'chosen_by'> & { chosen_by: ModuleChoice['chosen_by'] | 'user' };

/** A file in the bill's list. */
export interface BillFile {
  file: string;
  pages: number | null;
  sheets: Sheet[];
  calculated: Sheet[];
}

export const MAX_DRAWINGS = 30;
const NEW_TAB: Tab = { confirmed: false, step: 0, priced: false };

const POLL_MS = 1000;
const MAX_FAILED_POLLS = 5;
const REPRICE_DELAY_MS = 250;
const TAG_TYPES: Record<RowKind, LabelType[]> = { walls: ['wall'], openings: ['door', 'window'], slabs: ['slab'], columns: ['column'], rooms: [] };
/** The work that belongs to a row the user adds. */
const WORK_OF: Partial<Record<RowKind, ModuleName[]>> = {
  walls: ['brickwork'], openings: ['doors_windows', 'lintel'], slabs: ['slab'], columns: ['column'],
};

const withoutId = <T extends object>({ id, ...item }: Row<T>): T => item as unknown as T;
const isGone = (error: unknown) => error instanceof HttpErrorResponse && error.status === 404;

/** The pages to send for a file: none means all. */
export const pagesOf = ({ pages, total }: Chosen): PageChoice =>
  pages === null || total === null ? { pages: [], problem: '' } : parsePages(pages, total);

/** All state of the page. */
@Service()
export class Store {
  private readonly api = inject(Api);
  private nextId = 1;

  // The queue
  /** Chosen, but not sent to Gemma yet. */
  readonly files = signal<Chosen[]>([]);
  /** Why the chosen files can't be sent; empty if they can. */
  readonly filesProblem = computed(() => {
    const files = this.files();
    if (files.some((f) => f.error || pagesOf(f).problem)) return 'Correct or remove the files marked above.';
    const drawings = files.reduce((sum, f) => sum + (f.pages === null ? (f.total ?? 1) : pagesOf(f).pages.length), 0);
    const room = MAX_DRAWINGS - (this.job()?.sheets.length ?? 0);
    return drawings > room
      ? `That is ${drawings} drawings, and there is room for ${room}. Remove some, or choose fewer PDF pages.`
      : '';
  });
  readonly review = signal(true);
  readonly uploading = signal(false);
  readonly job = signal<ReadJob | null>(null);
  readonly readError = signal('');
  /** The ids of the sheets that are being taken out. */
  readonly removing = signal<string[]>([]);
  readonly reading = computed(() => this.uploading() || this.job()?.status === 'running');
  /** There are results, and nothing is waiting to be read or sent. */
  readonly finished = computed(
    () => !this.reading() && !this.files().length && !!(this.job()?.sheets.length || this.project()),
  );
  private jobId = '';
  private polling = false;
  private readonly removed = new Set<string>();

  // The drawings read so far, as edited by the user
  readonly project = signal<Project | null>(null);
  readonly walls = signal<Row<WallItem>[]>([]);
  readonly openings = signal<Row<OpeningItem>[]>([]);
  readonly slabs = signal<Row<SlabItem>[]>([]);
  readonly columns = signal<Row<ColumnItem>[]>([]);
  readonly rooms = signal<Row<RoomItem>[]>([]);
  /** The user's changes to tags, by file. Kept apart, because every new page can complete the tags of its file. */
  private readonly labelEdits = signal<Record<string, Record<string, LabelChange>>>({});
  /** Tags the user needed and the drawing did not have, by file. */
  private readonly addedLabels = signal<Record<string, Labels>>({});
  /** The modules the user has switched, by drawing. */
  private readonly workEdits = signal<Record<string, Partial<Record<ModuleName, boolean>>>>({});
  /** The electrical points the user has typed, by drawing. */
  private readonly pointEdits = signal<Record<string, number | null>>({});
  private readonly fileLabels = computed<Record<string, Labels>>(() =>
    Object.fromEntries(
      Object.entries(this.project()?.file_labels ?? {}).map(([file, tags]) => {
        const edits = this.labelEdits()[file] ?? {};
        return [file, Object.fromEntries(
          Object.entries({ ...this.addedLabels()[file], ...tags }).map(([tag, label]) => {
            const edit = edits[tag] ?? {};
            return [tag, { ...label, ...edit, assumed: label.assumed.filter((field) => !(field in edit)) }];
          }),
        )];
      }),
    ),
  );

  // The tabs: one for every drawing that was read
  readonly sheets = computed(() => this.project()?.sheets ?? []);
  /** The name of the drawing on show. */
  readonly selected = signal('');
  readonly sheet = computed(() => this.sheets().find((s) => s.name === this.selected()));
  /** The tags of the file on show. */
  readonly labels = computed<Labels>(() => this.fileLabels()[this.sheet()?.file ?? ''] ?? {});
  /** The modules of the drawing on show. */
  readonly work = computed(() => this.workOf(this.sheet()));
  readonly electricalPoints = computed(() => this.pointsOf(this.sheet()));
  /** The drawings with something to price. Schedules and elevations have nothing. */
  readonly withRows = computed(
    () => new Set([...this.walls(), ...this.openings(), ...this.slabs(), ...this.columns()].map((r) => r.sheet)),
    { equal: (a, b) => a.size === b.size && [...a].every((name) => b.has(name)) },
  );
  private readonly tabs = signal<Record<string, Tab>>({});
  readonly tab = computed(() => this.tabs()[this.selected()] ?? NEW_TAB);
  /** The drawings that were calculated. */
  readonly pricedSheets = computed(() => this.sheets().map((s) => s.name).filter((name) => this.isPriced(name)));
  /** How many drawings a complete estimate has: also those that are waiting, or could not be read. */
  readonly billable = computed(() => {
    const unread = this.job()?.sheets.filter((s) => s.state !== 'done').length ?? 0;
    return unread + this.sheets().filter((s) => this.withRows().has(s.name)).length;
  });

  // Cost
  readonly rates = signal<Rates>({});
  readonly norms = signal<Norms>({});
  /** The sizes that are not on the drawings. An empty one counts as its default. */
  readonly assumptions = signal<Assumptions>({});
  readonly defaultAssumptions = signal<Assumptions>({});
  private columnSizes: Partial<Record<SizeField, number>> = {};
  readonly defaultsError = signal('');
  private readonly billChoice = signal<BillChoice>('all');
  /** The user asked for the combined bill, so it stays when another tab is opened. */
  private wantsAll = false;
  /** Every file with at least one read drawing. */
  readonly billFiles = computed<BillFile[]>(() => {
    const files = new Map<string, BillFile>();
    for (const sheet of this.sheets()) {
      const entry = files.get(sheet.file) ?? { file: sheet.file, pages: sheet.pages, sheets: [], calculated: [] };
      entry.sheets.push(sheet);
      if (this.isPriced(sheet.name)) entry.calculated.push(sheet);
      files.set(sheet.file, entry);
    }
    return [...files.values()];
  });
  /** What the bill is for. Falls back when the chosen drawing was removed. */
  readonly bill = computed<BillChoice>(() => {
    const choice = this.billChoice();
    if (choice === 'all') return 'all';
    const file = this.billFiles().find((f) => f.file === choice.file);
    if (!file?.calculated.length) return 'all';
    return file.calculated.some((s) => s.page === choice.page) ? choice : { file: choice.file, page: null };
  }, { equal: (a, b) => JSON.stringify(a) === JSON.stringify(b) });
  /** The names of the drawings in the bill. */
  private readonly billSheets = computed(() => {
    const bill = this.bill();
    if (bill === 'all') return this.pricedSheets();
    const { calculated } = this.billFiles().find((f) => f.file === bill.file)!;
    return calculated.filter((s) => bill.page === null || s.page === bill.page).map((s) => s.name);
  }, { equal: (a, b) => a.join('\n') === b.join('\n') });
  private readonly billName = computed(() => {
    const bill = this.bill();
    const n = this.billSheets().length;
    if (bill === 'all') return n === 1 ? this.billSheets()[0] : `all ${n} calculated drawings`;
    const pages = this.billFiles().find((f) => f.file === bill.file)!.pages;
    if (pages === null || pages === 1) return bill.file;
    return bill.page === null ? `${bill.file} (${n} ${n === 1 ? 'page' : 'pages'})` : `${bill.file}, page ${bill.page}`;
  });
  /** The bill of every drawing in the bill on show. */
  readonly bills = signal<Bill[]>([]);
  readonly boq = computed(() => (this.bills().length ? addBills(this.bills().map((b) => b.boq)) : null));
  /** What `boq` is for. Set together with it, so that a bill never has the wrong name. */
  readonly boqName = signal('');
  readonly costError = signal('');
  /** Calculate was pressed and its bill is not on screen yet. */
  readonly billRequested = signal(false);

  /** What to price: one request for every drawing in the bill. Empty until the user has pressed Calculate. */
  readonly payloads = computed<{ name: string; request: QuantitiesRequest }[]>(() => {
    const defaults = this.defaultAssumptions();
    const rates = Object.fromEntries(Object.entries(this.rates()).map(([key, rate]) => [key, rate ?? 0]));
    const assumptions = Object.fromEntries(Object.entries(this.assumptions()).map(([key, v]) => [key, v ?? defaults[key]]));
    return this.billSheets().map((name) => {
      const sheet = this.sheets().find((s) => s.name === name)!;
      const own = <T extends { sheet: string | null }>(rows: Row<T>[]) => rows.filter((r) => r.sheet === name).map(withoutId);
      const tagged = <T extends { sheet: string | null; label: string }>(rows: Row<T>[]) => own(rows.filter((r) => r.label));
      const request: QuantitiesRequest = {
        extraction: {
          floor_level: sheet.floor_level,
          electrical_points: this.pointsOf(sheet),
          scale_note: '',
          warnings: [],
          walls: tagged(this.walls()).map((w) => ({ ...w, length_mm: w.length_mm ?? 0 })),
          openings: tagged(this.openings()).map((o) => ({ ...o, count: Math.round(o.count ?? 0) })),
          slabs: tagged(this.slabs()),
          columns: tagged(this.columns()).map((c) => ({ ...c, count: Math.round(c.count ?? 0) })),
          rooms: own(this.rooms()),
        },
        labels: this.fileLabels()[sheet.file] ?? {},
        rates,
        modules: this.workOf(sheet).filter((m) => m.use).map((m) => m.name),
        assumptions,
      };
      return { name, request };
    });
  });
  /** The last answer for every drawing, so that an edit prices only the drawings it changes. */
  private readonly priced = new Map<string, { asked: string; boq: Boq }>();

  constructor() {
    this.loadDefaults();
    toObservable(this.payloads)
      .pipe(
        debounceTime(REPRICE_DELAY_MS),
        switchMap((payloads) => {
          if (!payloads.length) return of({ bills: [], name: '', error: '' });
          const name = this.billName();
          return forkJoin(payloads.map((p) => this.price(p.name, p.request))).pipe(
            map((bills) => ({ bills, name, error: '' })),
            catchError((e) => of({ bills: [], name, error: messageOf(e) })),
          );
        }),
      )
      .subscribe(({ bills, name, error }) => {
        this.boqName.set(name);
        this.bills.set(bills);
        this.costError.set(error);
      });
  }

  private price(name: string, request: QuantitiesRequest): Observable<Bill> {
    const asked = JSON.stringify(request);
    const known = this.priced.get(name);
    if (known?.asked === asked) return of({ name, boq: known.boq });
    return this.api.quantities(request).pipe(
      tap((boq) => this.priced.set(name, { asked, boq })),
      map((boq) => ({ name, boq })),
    );
  }

  private isPriced(name: string): boolean {
    return !!this.tabs()[name]?.priced && this.withRows().has(name);
  }

  private pointsOf(sheet: Sheet | undefined): number | null {
    if (!sheet) return null;
    return sheet.name in this.pointEdits() ? this.pointEdits()[sheet.name] : sheet.electrical_points;
  }

  private workOf(sheet: Sheet | undefined): Module[] {
    const edits = this.workEdits()[sheet?.name ?? ''] ?? {};
    return (sheet?.work ?? []).map((m) => {
      const use = edits[m.name] ?? m.use;
      return use === m.use ? m : { ...m, use, chosen_by: 'user' };
    });
  }

  loadDefaults(): void {
    this.api.defaults().subscribe({
      next: ({ rates, norms, assumptions, standard_sizes }) => {
        this.rates.set(rates);
        this.norms.set(norms);
        this.assumptions.set(assumptions);
        this.defaultAssumptions.set(assumptions);
        this.columnSizes = standard_sizes.column;
        this.defaultsError.set('');
      },
      error: (e) => this.defaultsError.set(messageOf(e)),
    });
  }

  /** Add files to the list. PDFs are looked into at once, so that pages can be chosen. */
  choose(files: File[]): void {
    for (const file of files) {
      const isPdf = /\.pdf$/i.test(file.name);
      this.files.update((all) => [...all, { file, total: null, checking: isPdf, pages: null, error: '' }]);
      if (!isPdf) continue;
      this.api.pdfPages(file).subscribe({
        next: ({ pages }) => this.updateChosen(file, { total: pages, checking: false }),
        error: (e) => {
          const refused = e instanceof HttpErrorResponse && e.status >= 400 && e.status < 500;
          this.updateChosen(file, { checking: false, error: refused ? messageOf(e) : '' }); // else it is checked when it is sent
        },
      });
    }
  }

  updateChosen(file: File, change: Partial<Chosen>): void {
    this.files.update((all) => all.map((f) => (f.file === file ? { ...f, ...change } : f)));
  }

  /** Forget all drawings, corrections and bills. The rates and assumed sizes stay. */
  startNew(): void {
    this.jobId = '';
    this.job.set(null);
    this.show(null);
    this.billChoice.set('all');
    this.wantsAll = false;
    this.readError.set('');
  }

  /** Put the chosen files in Gemma's queue. */
  async read(): Promise<void> {
    const files = this.files();
    this.uploading.set(true);
    this.readError.set('');
    try {
      this.jobId = (
        await firstValueFrom(
          this.api.read(files.map((f) => f.file), files.map((f) => pagesOf(f).pages), this.review(), this.jobId),
        )
      ).job_id;
      this.files.update((now) => now.filter((f) => !files.includes(f)));
      this.apply(await firstValueFrom(this.api.job(this.jobId)));
    } catch (e) {
      this.readError.set(messageOf(e));
      if (isGone(e)) this.forgetJob();
    } finally {
      this.uploading.set(false);
    }
    void this.poll();
  }

  /** Take a drawing out, whatever its state. If Gemma is reading it, that stops. */
  async remove(sheet: SheetProgress): Promise<void> {
    this.removing.update((ids) => [...ids, sheet.id]);
    try {
      const job = await firstValueFrom(this.api.removeSheet(this.jobId, sheet.id));
      this.removed.add(sheet.id); // an answer that is still on its way may have it
      this.apply(job);
    } catch (e) {
      if (isGone(e)) {
        this.removed.add(sheet.id);
        if (this.job()) this.apply(this.job()!);
      } else this.readError.set(`${sheet.name} was not removed. ${messageOf(e)}`);
    } finally {
      this.removing.update((ids) => ids.filter((id) => id !== sheet.id));
    }
  }

  /** Follow the queue until every drawing is read, failed or removed. */
  private async poll(): Promise<void> {
    if (this.polling) return;
    this.polling = true;
    let failures = 0;
    while (this.jobId && this.job()?.status !== 'done') {
      await new Promise((resolve) => setTimeout(resolve, POLL_MS));
      try {
        const job = await firstValueFrom(this.api.job(this.jobId));
        if (failures >= MAX_FAILED_POLLS) this.readError.set('');
        failures = 0;
        this.apply(job);
      } catch (e) {
        if (isGone(e)) {
          this.readError.set(messageOf(e));
          this.forgetJob();
        } else if (++failures >= MAX_FAILED_POLLS) this.readError.set(messageOf(e)); // and keep trying
      }
    }
    this.polling = false;
  }

  /** The server has lost the job, e.g. after a restart. What was read stays on the page. */
  private forgetJob(): void {
    this.jobId = '';
    this.job.set(null);
  }

  private apply(job: ReadJob): void {
    const sheets = job.sheets.filter((s) => !this.removed.has(s.id));
    const running = sheets.some((s) => s.state === 'waiting' || s.state === 'reading');
    this.job.set({ ...job, sheets, status: running ? 'running' : 'done' });
    this.show(job.project);
  }

  /** Bring in newly read drawings and drop removed ones. The user's edits to the others stay. */
  private show(project: Project | null): void {
    const sheets = (project?.sheets ?? []).filter((s) => !this.removed.has(s.id));
    const old = this.sheets();
    const ids = (list: Sheet[]) => list.map((s) => s.id).join();
    if (ids(sheets) === ids(old)) {
      // Tags can still change: a removed drawing takes its own along
      if (project && JSON.stringify(project.file_labels) !== JSON.stringify(this.project()?.file_labels)) {
        this.project.set({ ...project, sheets });
      }
      return;
    }

    const known = new Set(old.map((s) => s.id));
    const added = sheets.filter((s) => !known.has(s.id)).map((s) => s.name);
    const names = new Set(sheets.filter((s) => known.has(s.id)).map((s) => s.name));
    const update = <T extends { sheet: string | null }>(rows: Row<T>[], fresh: T[]): Row<T>[] => [
      ...rows.filter((r) => names.has(r.sheet ?? '')),
      ...fresh.filter((r) => added.includes(r.sheet ?? '')).map((r) => this.row(r)),
    ];
    const extraction = project?.extraction;
    this.walls.update((rows) => update(rows, extraction?.walls ?? []));
    this.openings.update((rows) => update(rows, extraction?.openings ?? []));
    this.slabs.update((rows) => update(rows, extraction?.slabs ?? []));
    this.columns.update((rows) => update(rows, extraction?.columns ?? []));
    this.rooms.update((rows) => update(rows, extraction?.rooms ?? []));
    // A later drawing or file may have the name of a removed one, and must not get its edits
    const keep = <T>(all: Record<string, T>, known: Set<string>) => Object.fromEntries(Object.entries(all).filter(([key]) => known.has(key)));
    const files = new Set(sheets.filter((s) => names.has(s.name)).map((s) => s.file));
    this.tabs.update((tabs) => keep(tabs, names));
    this.workEdits.update((edits) => keep(edits, names));
    this.pointEdits.update((edits) => keep(edits, names));
    this.labelEdits.update((edits) => keep(edits, files));
    this.addedLabels.update((added) => keep(added, files));
    this.project.set(project && sheets.length ? { ...project, sheets } : null);

    if (!sheets.some((s) => s.name === this.selected())) {
      const place = old.findIndex((s) => s.name === this.selected());
      this.select(sheets[Math.min(Math.max(place, 0), sheets.length - 1)]?.name ?? '');
    }
  }

  select(name: string): void {
    this.selected.set(name);
    if (this.tab().priced) this.followTab();
  }

  updateTab(change: Partial<Tab>): void {
    this.tabs.update((tabs) => ({ ...tabs, [this.selected()]: { ...this.tab(), ...change } }));
  }

  calculate(): void {
    this.updateTab({ priced: true });
    this.followTab();
    this.billRequested.set(true);
  }

  /** Show the bill of the drawing on show, unless the user wants the combined one. */
  private followTab(): void {
    const sheet = this.sheets().find((s) => s.name === this.selected());
    if (sheet && !this.wantsAll) {
      this.billChoice.set({ file: sheet.file, page: sheet.page });
    }
  }

  showBillFor(choice: BillChoice): void {
    this.wantsAll = choice === 'all';
    this.billChoice.set(choice);
  }

  setRate(key: string, rate: number | null): void {
    this.rates.update((rates) => ({ ...rates, [key]: rate }));
  }

  setAssumption(key: string, value: number | string | null): void {
    this.assumptions.update((all) => ({ ...all, [key]: value }));
  }

  /** Switch a module of the drawing on show. */
  setModule(name: ModuleName, use: boolean): void {
    this.workEdits.update((edits) => ({ ...edits, [this.selected()]: { ...edits[this.selected()], [name]: use } }));
  }

  setElectricalPoints(points: number | null): void {
    this.pointEdits.update((edits) => ({ ...edits, [this.selected()]: points === null ? null : Math.round(points) }));
  }

  /** Change a tag of the file on show. A size the user has typed is no longer an assumed one. */
  updateLabel(tag: string, change: LabelChange): void {
    const file = this.sheet()?.file ?? '';
    this.labelEdits.update((edits) => ({ ...edits, [file]: { ...edits[file], [tag]: { ...edits[file]?.[tag], ...change } } }));
  }

  updateRow(kind: 'walls', id: number, change: Partial<WallItem>): void;
  updateRow(kind: 'openings', id: number, change: Partial<OpeningItem>): void;
  updateRow(kind: 'slabs', id: number, change: Partial<SlabItem>): void;
  updateRow(kind: 'columns', id: number, change: Partial<ColumnItem>): void;
  updateRow(kind: 'rooms', id: number, change: Partial<RoomItem>): void;
  updateRow(kind: RowKind, id: number, change: object): void {
    const edit = <T extends { id: number }>(rows: T[]) => rows.map((r) => (r.id === id ? { ...r, ...change } : r));
    if (kind === 'walls') this.walls.update(edit);
    else if (kind === 'openings') this.openings.update(edit);
    else if (kind === 'slabs') this.slabs.update(edit);
    else if (kind === 'columns') this.columns.update(edit);
    else this.rooms.update(edit);
  }

  addRow(kind: RowKind): void {
    if (kind === 'columns' && !this.tagsFor('columns').length) this.addColumnTag();
    this.includeWorkOf(kind);
    const common = { label: this.tagsFor(kind)[0] ?? '', confidence: 1, sheet: this.selected() };
    if (kind === 'walls') {
      const wall = this.row({ ...common, length_mm: null, source_text: '(added by hand)' });
      this.walls.update((rows) => [...rows, wall]);
    } else if (kind === 'openings') {
      const opening = this.row({ ...common, count: 1, wall: null });
      this.openings.update((rows) => [...rows, opening]);
    } else if (kind === 'columns') {
      const column = this.row({ ...common, count: 1 });
      this.columns.update((rows) => [...rows, column]);
    } else if (kind === 'rooms') {
      const room = this.row({ name: '', confidence: 1, sheet: this.selected() });
      this.rooms.update((rows) => [...rows, room]);
    } else {
      const slab = this.row({ ...common, length_mm: null, width_mm: null, area_m2: null });
      this.slabs.update((rows) => [...rows, slab]);
    }
  }

  /** Most plans have no columns, so there is no tag for the first one that is added by hand. */
  private addColumnTag(): void {
    const file = this.sheet()?.file ?? '';
    const tag = ['C1', 'COL1', 'COL2'].find((t) => !(t in this.labels())) ?? 'COLUMN';
    const label: LabelDef = {
      type: 'column', wall_kind: null, material: null, thickness_mm: null, height_mm: null, width_mm: null,
      ...this.columnSizes, assumed: Object.keys(this.columnSizes),
    };
    this.addedLabels.update((added) => ({ ...added, [file]: { ...added[file], [tag]: label } }));
  }

  /** A rule leaves work out when nothing was read for it. That ends with the first row the user adds. */
  private includeWorkOf(kind: RowKind): void {
    const switched = this.workEdits()[this.selected()] ?? {};
    for (const m of this.work()) {
      if (!m.use && WORK_OF[kind]?.includes(m.name) && !(m.name in switched)) this.setModule(m.name, true);
    }
  }

  removeRow(kind: RowKind, id: number): void {
    const without = <T extends { id: number }>(rows: T[]) => rows.filter((r) => r.id !== id);
    if (kind === 'walls') this.walls.update(without);
    else if (kind === 'openings') this.openings.update(without);
    else if (kind === 'slabs') this.slabs.update(without);
    else if (kind === 'columns') this.columns.update(without);
    else this.rooms.update(without);
  }

  /** The tags that fit a table, e.g. doors and windows for openings. */
  tagsFor(kind: RowKind): string[] {
    return Object.entries(this.labels())
      .filter(([, label]) => TAG_TYPES[kind].includes(label.type))
      .map(([tag]) => tag);
  }

  private row<T extends object>(item: T): Row<T> {
    return { ...item, id: this.nextId++ };
  }
}
