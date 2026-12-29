import { HttpErrorResponse } from '@angular/common/http';
import { Service, computed, inject, signal } from '@angular/core';
import { toObservable } from '@angular/core/rxjs-interop';
import { catchError, debounceTime, firstValueFrom, map, of, switchMap } from 'rxjs';
import { Api, messageOf } from './api';
import {
  Boq, LabelDef, LabelType, Labels, Norms, OpeningItem, Project, QuantitiesRequest, Rates, ReadJob, SizeField,
  SlabItem, WallItem,
} from './models';

export type Row<T> = T & { id: number };
export type RowKind = 'walls' | 'openings' | 'slabs';

const POLL_MS = 1000;
const MAX_FAILED_POLLS = 5;
const REPRICE_DELAY_MS = 250;
const TAG_TYPES: Record<RowKind, LabelType[]> = { walls: ['wall'], openings: ['door', 'window'], slabs: ['slab'] };

/** All state of the page. */
@Service()
export class Store {
  private readonly api = inject(Api);
  private nextId = 1;

  // Reading
  readonly files = signal<File[]>([]);
  readonly review = signal(true);
  readonly reading = signal(false);
  readonly job = signal<ReadJob | null>(null);
  readonly readError = signal('');

  // The reading, as edited by the user
  readonly project = signal<Project | null>(null);
  readonly labels = signal<Labels>({});
  readonly walls = signal<Row<WallItem>[]>([]);
  readonly openings = signal<Row<OpeningItem>[]>([]);
  readonly slabs = signal<Row<SlabItem>[]>([]);
  readonly selected = signal('');

  // Cost
  readonly rates = signal<Rates>({});
  readonly norms = signal<Norms>({});
  readonly defaultsError = signal('');
  readonly priced = signal(false);
  readonly boq = signal<Boq | null>(null);
  readonly costError = signal('');

  /** What to price; null until the user has pressed Calculate. */
  readonly payload = computed<QuantitiesRequest | null>(() => {
    const project = this.project();
    if (!project || !this.priced()) return null;
    return {
      extraction: {
        ...project.extraction,
        walls: this.clean(this.walls()).map((w) => ({ ...w, length_mm: w.length_mm ?? 0 })),
        openings: this.clean(this.openings()).map((o) => ({ ...o, count: Math.round(o.count ?? 0) })),
        slabs: this.clean(this.slabs()),
      },
      labels: this.labels(),
      rates: Object.fromEntries(Object.entries(this.rates()).map(([key, rate]) => [key, rate ?? 0])),
    };
  });

  constructor() {
    this.loadDefaults();
    toObservable(this.payload)
      .pipe(
        debounceTime(REPRICE_DELAY_MS),
        switchMap((payload) =>
          payload
            ? this.api.quantities(payload).pipe(
                map((boq) => ({ boq, error: '' })),
                catchError((e) => of({ boq: null, error: messageOf(e) })),
              )
            : of({ boq: null, error: '' }),
        ),
      )
      .subscribe(({ boq, error }) => {
        this.boq.set(boq);
        this.costError.set(error);
      });
  }

  loadDefaults(): void {
    this.api.defaults().subscribe({
      next: ({ rates, norms }) => {
        this.rates.set(rates);
        this.norms.set(norms);
        this.defaultsError.set('');
      },
      error: (e) => this.defaultsError.set(messageOf(e)),
    });
  }

  async read(): Promise<void> {
    this.reading.set(true);
    this.readError.set('');
    this.job.set(null);
    try {
      const { job_id } = await firstValueFrom(this.api.read(this.files(), this.review()));
      const job = await this.waitFor(job_id);
      if (job.project) this.show(job.project);
      else this.readError.set(job.error || 'The drawings could not be read. Try again.');
    } catch (e) {
      this.readError.set(messageOf(e));
    } finally {
      this.reading.set(false);
    }
  }

  private async waitFor(id: string): Promise<ReadJob> {
    for (let failures = 0; ; ) {
      try {
        const job = await firstValueFrom(this.api.job(id));
        this.job.set(job);
        failures = 0;
        if (job.status !== 'running') return job;
      } catch (e) {
        const gone = e instanceof HttpErrorResponse && e.status === 404;
        if (gone || ++failures >= MAX_FAILED_POLLS) throw e;
      }
      await new Promise((resolve) => setTimeout(resolve, POLL_MS));
    }
  }

  private show(project: Project): void {
    const { walls, openings, slabs } = project.extraction;
    this.project.set(project);
    this.labels.set(project.labels);
    this.walls.set(walls.map((w) => this.row(w)));
    this.openings.set(openings.map((o) => this.row(o)));
    this.slabs.set(slabs.map((s) => this.row(s)));
    this.selected.set(project.sheets.find((s) => s.ok)?.name ?? '');
    this.priced.set(false);
  }

  setRate(key: string, rate: number | null): void {
    this.rates.update((rates) => ({ ...rates, [key]: rate }));
  }

  /** Change a tag. A size the user has typed is no longer an assumed one. */
  updateLabel(tag: string, change: Partial<Pick<LabelDef, 'type' | 'wall_kind' | SizeField>>): void {
    this.labels.update((labels) => ({
      ...labels,
      [tag]: { ...labels[tag], ...change, assumed: labels[tag].assumed.filter((field) => !(field in change)) },
    }));
  }

  updateRow(kind: 'walls', id: number, change: Partial<WallItem>): void;
  updateRow(kind: 'openings', id: number, change: Partial<OpeningItem>): void;
  updateRow(kind: 'slabs', id: number, change: Partial<SlabItem>): void;
  updateRow(kind: RowKind, id: number, change: object): void {
    const edit = <T extends { id: number }>(rows: T[]) => rows.map((r) => (r.id === id ? { ...r, ...change } : r));
    if (kind === 'walls') this.walls.update(edit);
    else if (kind === 'openings') this.openings.update(edit);
    else this.slabs.update(edit);
  }

  addRow(kind: RowKind): void {
    const common = { label: this.tagsFor(kind)[0] ?? '', confidence: 1, sheet: this.selected() };
    if (kind === 'walls') {
      const wall = this.row({ ...common, length_mm: null, source_text: '(added by hand)' });
      this.walls.update((rows) => [...rows, wall]);
    } else if (kind === 'openings') {
      const opening = this.row({ ...common, count: 1 });
      this.openings.update((rows) => [...rows, opening]);
    } else {
      const slab = this.row({ ...common, length_mm: null, width_mm: null, area_m2: null });
      this.slabs.update((rows) => [...rows, slab]);
    }
  }

  removeRow(kind: RowKind, id: number): void {
    const without = <T extends { id: number }>(rows: T[]) => rows.filter((r) => r.id !== id);
    if (kind === 'walls') this.walls.update(without);
    else if (kind === 'openings') this.openings.update(without);
    else this.slabs.update(without);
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

  /** Rows as the backend wants them: without ids, and without rows that have no tag yet. */
  private clean<T extends { label: string }>(rows: Row<T>[]): T[] {
    return rows.filter((r) => r.label).map(({ id, ...item }) => item as unknown as T);
  }
}
