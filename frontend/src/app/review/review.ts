import {
  ChangeDetectionStrategy, Component, ElementRef, Injector, afterNextRender, computed, inject, signal, viewChild,
} from '@angular/core';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { Rates } from '../rates/rates';
import { Readings } from '../readings/readings';
import { Store } from '../store';

const STEPS = ['Check the readings', 'Set your rates'];
const SLIDE_MS = 450;
const EASING = 'cubic-bezier(0.65, 0, 0.35, 1)';

/** The window of one drawing. Two slides, moved only with the arrows: check the readings, then set the rates. */
@Component({
  selector: 'app-review',
  imports: [MatCheckboxModule, Readings, Rates],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './review.html',
  styleUrl: './review.scss',
})
export class Review {
  protected readonly store = inject(Store);
  protected readonly steps = STEPS;
  protected readonly moving = signal(false);
  protected readonly step = computed(() => this.store.tab().step);
  protected readonly canGoOn = computed(() => this.step() < STEPS.length - 1 && this.store.tab().confirmed);

  private readonly injector = inject(Injector);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef).nativeElement;
  private readonly frame = viewChild.required<ElementRef<HTMLElement>>('frame');
  private readonly title = viewChild.required<ElementRef<HTMLElement>>('title');

  protected go(by: -1 | 1): void {
    if (this.moving()) return;
    const from = this.step();
    const to = from + by;
    const frame = this.frame().nativeElement;
    const oldHeight = frame.offsetHeight;
    this.moving.set(true); // both slides now have their full height
    this.store.updateTab({ step: to });
    afterNextRender(() => void this.animate(frame, oldHeight, from, to), { injector: this.injector });
  }

  /** Slide sideways while the window takes the height of the new slide, so that the cost below moves smoothly too. */
  private async animate(frame: HTMLElement, oldHeight: number, from: number, to: number): Promise<void> {
    const track = frame.firstElementChild as HTMLElement;
    const border = frame.offsetHeight - frame.clientHeight;
    const newHeight = (track.children[to] as HTMLElement).offsetHeight + border;
    const still = globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    const timing = { duration: still ? 0 : SLIDE_MS, easing: EASING };
    const place = (step: number) => ({ transform: `translateX(${(-100 * step) / STEPS.length}%)` });

    const slide = track.animate([place(from), place(to)], timing);
    frame.animate([{ height: `${oldHeight}px` }, { height: `${newHeight}px` }], timing);
    this.title().nativeElement.focus({ preventScroll: true }); // the pressed arrow may be disabled now
    if (this.host.getBoundingClientRect().top < 0) this.host.scrollIntoView();

    await slide.finished;
    this.moving.set(false);
  }
}
