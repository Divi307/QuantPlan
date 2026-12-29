import {
  ChangeDetectionStrategy, Component, ElementRef, Injector, afterNextRender, afterRenderEffect, computed, inject, viewChild,
} from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { Readings } from '../readings/readings';
import { Store } from '../store';

const SLIDE_MS = 450;
const EASING = 'cubic-bezier(0.65, 0, 0.35, 1)';

/** What Gemma read, one plan at a time. The arrows go from plan to plan, and one button confirms them all. */
@Component({
  selector: 'app-review',
  imports: [MatButtonModule, Readings],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './review.html',
  styleUrl: './review.scss',
})
export class Review {
  protected readonly store = inject(Store);
  protected readonly place = computed(() => this.store.sheets().findIndex((s) => s.name === this.store.selected()));
  protected readonly before = computed(() => this.store.sheets()[this.place() - 1]?.name);
  protected readonly after = computed(() => this.store.sheets()[this.place() + 1]?.name);
  protected readonly isNew = computed(() => this.store.ratesAsked() === 'done' && this.store.pending().includes(this.store.selected()));
  protected readonly label = computed(() => {
    const n = this.store.pending().length;
    if (this.store.ratesAsked() !== 'done') return n === 1 ? 'Readings are correct' : `All ${n} readings are correct`;
    return n === 1 ? 'Accept and update total' : `Accept ${n} plans and update total`;
  });

  private readonly injector = inject(Injector);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef).nativeElement;
  private readonly frame = viewChild.required<ElementRef<HTMLElement>>('frame');
  private readonly title = viewChild.required<ElementRef<HTMLElement>>('title');

  constructor() {
    afterRenderEffect(() => {
      if (!this.store.plansRequested()) return;
      this.store.plansRequested.set(false);
      this.host.scrollIntoView();
      this.title().nativeElement.focus({ preventScroll: true });
    });
  }

  protected confirm(): void {
    this.store.confirm();
    if (this.store.ratesAsked() === 'open') {
      afterNextRender(() => document.getElementById('rates')?.scrollIntoView(), { injector: this.injector });
    }
  }

  protected go(by: -1 | 1): void {
    const name = by < 0 ? this.before() : this.after();
    if (!name) return;
    const oldHeight = this.frame().nativeElement.offsetHeight;
    this.store.select(name);
    afterNextRender(() => this.animate(oldHeight, by), { injector: this.injector });
  }

  /** The new plan slides in from the side of the arrow, while the window takes its height. */
  private animate(oldHeight: number, by: -1 | 1): void {
    const frame = this.frame().nativeElement;
    const still = globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    const timing = { duration: still ? 0 : SLIDE_MS, easing: EASING };
    frame.animate([{ height: `${oldHeight}px` }, { height: `${frame.offsetHeight}px` }], timing);
    frame.firstElementChild?.animate([{ transform: `translateX(${by * 100}%)` }, { transform: 'none' }], timing);
    this.title().nativeElement.focus({ preventScroll: true }); // the pressed arrow may be disabled now
    if (this.host.getBoundingClientRect().top < 0) this.host.scrollIntoView();
  }
}
