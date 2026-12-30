import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { Store } from '../store';

/** Short messages right under the header. They leave by themselves. */
@Component({
  selector: 'app-notices',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="list" role="status" aria-live="polite">
      @for (n of store.notices(); track n.id) {
        <p [class]="n.kind">
          <span>{{ n.text }}</span>
          <button type="button" aria-label="Close this message" (click)="store.dismiss(n.id)">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18" /></svg>
          </button>
        </p>
      }
    </div>
  `,
  styles: `
    :host { position: absolute; top: 100%; left: 0; right: 0; pointer-events: none; }
    .list { display: grid; justify-items: center; }
    p {
      display: flex; align-items: center; gap: 0.75rem; width: min(100%, 44rem); padding: 0.4rem 0.5rem 0.4rem 1rem;
      border: 1px solid var(--ink); border-top: 0; border-left: 6px solid var(--teal);
      background: var(--paper); color: var(--ink); line-height: 1.35; pointer-events: auto;
    }
    span { flex: 1; min-width: 0; overflow-wrap: anywhere; }
    .check { border-left-color: var(--ochre); }
    .problem { border-left-color: var(--brick); color: var(--ink); font-weight: inherit; }
    button { flex: none; display: grid; place-items: center; width: 2.25rem; height: 2.25rem; border: 0; background: none; color: inherit; cursor: pointer; }
    svg { width: 1.125rem; fill: none; stroke: currentColor; stroke-width: 2.25; stroke-linecap: round; }
  `,
})
export class Notices {
  protected readonly store = inject(Store);
}
