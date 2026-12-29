import { ChangeDetectionStrategy, Component, DestroyRef, computed, effect, inject, signal } from '@angular/core';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { SheetProgress } from '../models';
import { Store } from '../store';

/** The queue: what Gemma is doing with every drawing, as it happens. */
@Component({
  selector: 'app-progress',
  imports: [MatProgressBarModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './progress.html',
  styleUrl: './progress.scss',
})
export class Progress {
  protected readonly store = inject(Store);
  private started = Date.now();
  protected readonly seconds = signal(0);

  protected readonly sheets = computed(() => this.store.job()?.sheets ?? []);
  protected readonly finished = computed(
    () => this.sheets().filter((s) => s.state === 'done' || s.state === 'failed').length,
  );
  protected readonly percent = computed(() => {
    const sheets = this.sheets();
    return sheets.length ? Math.round(sheets.reduce((sum, s) => sum + s.percent, 0) / sheets.length) : 0;
  });
  protected readonly clock = computed(
    () => `${Math.floor(this.seconds() / 60)}:${String(this.seconds() % 60).padStart(2, '0')}`,
  );

  constructor() {
    // The clock starts again with every new round of drawings
    effect(() => {
      if (!this.store.reading()) return;
      this.started = Date.now();
      this.seconds.set(0);
    });
    const timer = setInterval(() => {
      if (this.store.reading()) this.seconds.set(Math.floor((Date.now() - this.started) / 1000));
    }, 1000);
    inject(DestroyRef).onDestroy(() => clearInterval(timer));
  }

  /** e.g. "3 tags, 5 walls"; empty until something has been read. */
  protected found({ found }: SheetProgress): string {
    const count = (n: number, one: string, many: string) => (n ? [`${n} ${n === 1 ? one : many}`] : []);
    return [
      ...count(found.tags, 'tag', 'tags'),
      ...count(found.walls, 'wall', 'walls'),
      ...count(found.openings, 'opening', 'openings'),
      ...count(found.slabs, 'slab', 'slabs'),
    ].join(', ');
  }
}
