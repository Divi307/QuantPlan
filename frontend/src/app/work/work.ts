import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { MODULES } from '../names';
import { Store } from '../store';

const CHOSEN_BY = { gemma: 'Chosen by Gemma', rule: 'Set by a rule', user: 'Changed by you' };

/** The kinds of work in a drawing's estimate: who chose them, and why. The user has the last word. */
@Component({
  selector: 'app-work',
  imports: [MatSlideToggleModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <header>
      <h3>What this estimate includes</h3>
      <p class="hint">
        {{ byGemma() ? 'Gemma chose the work this drawing needs, and fixed rules checked the choice.' : 'Gemma had no time to choose the work, so standard rules did.' }}
        Switch anything on or off.
        <b class="seen">Seen</b> is on the drawing, <b class="implied">Implied</b> is needed to carry what was seen, and
        <b class="assumed">Assumed</b> is usual in a finished building.
      </p>
    </header>
    <ul>
      @for (m of modules(); track m.name) {
        <li [class.off]="!m.use">
          <mat-slide-toggle [checked]="m.use" (change)="store.setModule(m.name, $event.checked)">{{ m.title }}</mat-slide-toggle>
          <b [class]="m.mark.toLowerCase()">{{ m.mark }}</b>
          <p>{{ m.reason }} <span class="who">{{ m.who }}</span></p>
        </li>
      }
    </ul>
  `,
  styles: `
    :host { display: grid; gap: 1rem; padding: 1.25rem; background: var(--paper); }
    header { display: grid; gap: 0.25rem; }
    ul { margin: 0; padding: 0; list-style: none; border-top: 2px solid var(--ink); }
    li {
      display: grid; grid-template-columns: minmax(0, 20rem) 5.5rem minmax(0, 1fr); gap: 0.25rem 1rem; align-items: center;
      padding: 0.5rem 0; border-bottom: 1px solid var(--line);
    }
    li b { justify-self: start; }
    b { padding: 0 0.4rem; border: 1px solid; border-radius: 3px; font-size: 0.875rem; font-weight: 500; }
    .seen { border-color: var(--teal); background: var(--teal-tint); color: var(--ink); }
    .implied { border-color: var(--ink-soft); color: var(--ink-soft); }
    .assumed { border-color: var(--ochre); background: var(--ochre-tint); color: var(--ochre-ink); }
    p { overflow-wrap: anywhere; }
    .off p { color: var(--ink-soft); }
    .who { color: var(--teal); font-weight: 500; white-space: nowrap; }
    @media (max-width: 800px) {
      li { grid-template-columns: minmax(0, 1fr) auto; }
      li p { grid-column: 1 / -1; }
    }
  `,
})
export class Work {
  protected readonly store = inject(Store);
  protected readonly byGemma = computed(() => !!this.store.sheet()?.work.some((m) => m.chosen_by === 'gemma'));
  protected readonly modules = computed(() =>
    this.store.work().map((m) => ({ ...m, title: MODULES[m.name][0], mark: MODULES[m.name][1], who: CHOSEN_BY[m.chosen_by] })),
  );
}
