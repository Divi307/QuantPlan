import { ChangeDetectionStrategy, Component, ElementRef, afterRenderEffect, computed, inject, viewChild } from '@angular/core';
import { Store } from '../store';

/** A tab for every drawing that was read. New ones join while Gemma works through the queue. */
@Component({
  selector: 'app-sheets-nav',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <nav #nav aria-label="Drawings">
      @for (s of store.sheets(); track s.id) {
        <button type="button" animate.enter="arrive" [attr.aria-current]="s.name === store.selected() ? 'true' : null" (click)="store.select(s.name)">
          {{ s.name }}
          @if (store.pricedSheets().includes(s.name)) { <span class="priced">In total</span> }
          @else if (store.ratesAsked() === 'done' && store.pending().includes(s.name)) { <span class="new">New</span> }
        </button>
      }
    </nav>
    @if (waiting(); as n) {
      <p class="hint" role="status">{{ n }} more {{ n === 1 ? 'drawing is' : 'drawings are' }} being read</p>
    }
  `,
  styles: `
    :host { display: flex; flex-wrap: wrap; align-items: center; gap: 0 1.5rem; margin-bottom: 0.75rem; }
    nav { display: flex; gap: 0.25rem; min-width: 0; max-width: 100%; overflow-x: auto; }
    button {
      flex: none; max-width: 16rem; padding: 0.5rem 0.875rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
      border: 0; border-bottom: 3px solid var(--line); background: none; color: var(--ink-soft); font: inherit; cursor: pointer;
      transition: border-color 200ms, color 200ms;
    }
    button:hover { color: var(--ink); border-color: var(--teal); }
    button[aria-current] { color: var(--ink); border-color: var(--ink); font-weight: 600; }
    button:focus-visible { outline-offset: -3px; }
    .priced { margin-left: 0.375rem; color: var(--teal); font-size: 0.875rem; font-weight: 500; }
    .new { margin-left: 0.375rem; padding: 0 0.35rem; border-radius: 3px; background: var(--ochre-tint); color: var(--ochre-ink); font-size: 0.875rem; font-weight: 500; }
    .arrive { animation: arrive 500ms cubic-bezier(0.65, 0, 0.35, 1); }
    @keyframes arrive { from { max-width: 0; padding-inline: 0; opacity: 0; } }
  `,
})
export class SheetsNav {
  protected readonly store = inject(Store);
  private readonly nav = viewChild.required<ElementRef<HTMLElement>>('nav');

  constructor() {
    // The arrows can go to a tab that is out of view
    afterRenderEffect(() => {
      this.store.selected();
      const nav = this.nav().nativeElement;
      const tab = nav.querySelector('[aria-current]')?.getBoundingClientRect();
      const box = nav.getBoundingClientRect();
      if (tab && (tab.left < box.left || tab.right > box.right)) nav.scrollLeft += tab.left - box.left;
    });
  }

  protected readonly waiting = computed(
    () => this.store.job()?.sheets.filter((s) => s.state === 'waiting' || s.state === 'reading').length ?? 0,
  );
}
