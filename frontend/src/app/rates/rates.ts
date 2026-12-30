import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { ASSUMPTIONS, RATES } from '../names';
import { Store } from '../store';

@Component({
  selector: 'app-rates',
  imports: [MatButtonModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="card">
      <p class="hint">{{ store.ratesAsked() === 'done' ? 'Every bill uses these rates and follows each change.' : 'These are placeholder prices. Change them to your local rates. You enter them once for all drawings, and can change them later in the bill.' }}</p>
      <table class="data">
        <thead><tr><th>Material</th><th class="num">Rate (₹)</th><th>Unit</th></tr></thead>
        <tbody>
          @for (row of rows(); track row.key) {
            <tr>
              <td class="plain">{{ row.name }}</td>
              <td><input class="field" type="number" min="0" [attr.aria-label]="'Rate for ' + row.name + ' in rupees'" [value]="row.rate" (input)="store.setRate(row.key, number($event))" /></td>
              <td class="plain unit">{{ row.unit }}</td>
            </tr>
          }
        </tbody>
      </table>
      <details>
        <summary>Assumed sizes</summary>
        <p class="hint">These sizes are not on the drawings. Ask your engineer. All drawings use the same ones.</p>
        <table class="data">
          <tbody>
            @for (row of sizes(); track row.key) {
              <tr>
                <td class="plain">{{ row.name }}</td>
                @if (row.key === 'wall_finish') {
                  <td colspan="2">
                    <select class="field" [attr.aria-label]="row.name" (change)="store.setAssumption(row.key, $any($event.target).value)">
                      @for (f of finishes; track f.value) { <option [value]="f.value" [selected]="f.value === row.value">{{ f.name }}</option> }
                    </select>
                  </td>
                } @else {
                  <td><input class="field" type="number" min="0" [attr.aria-label]="row.name" [placeholder]="row.standard" [value]="row.value" (input)="store.setAssumption(row.key, number($event))" /></td>
                  <td class="plain unit">{{ row.unit }}</td>
                }
              </tr>
            }
          </tbody>
        </table>
      </details>
      @if (store.ratesAsked() !== 'done') {
        <button matButton="filled" type="button" [disabled]="!store.pending().length" (click)="store.accept()">Calculate total BOQ</button>
        @if (!store.pending().length) { <p class="hint">There is nothing to price on these drawings yet.</p> }
      }
    </div>
  `,
  styles: `
    :host { display: grid; gap: 1.5rem; }
    .card { display: grid; gap: 1.5rem; justify-items: start; width: 100%; max-width: 34rem; margin-inline: auto; padding: 1.25rem; background: var(--paper); }
    .unit { width: 6rem; padding-left: 0.5rem; color: var(--ink-soft); white-space: nowrap; }
    details { width: 100%; }
    summary { cursor: pointer; color: var(--teal); font-weight: 500; }
    details .hint { margin-block: 0.5rem; }
  `,
})
export class Rates {
  protected readonly store = inject(Store);
  protected readonly finishes = [
    { value: 'paint', name: 'Putty and paint' },
    { value: 'whitewash', name: 'Whitewash' },
    { value: 'none', name: 'None' },
  ];
  protected readonly rows = computed(() =>
    Object.entries(this.store.rates()).map(([key, rate]) => {
      const [name, unit] = RATES[key] ?? [key, ''];
      return { key, name, unit, rate };
    }),
  );
  protected readonly sizes = computed(() =>
    Object.entries(this.store.assumptions()).map(([key, value]) => {
      const [name, unit] = ASSUMPTIONS[key] ?? [key, ''];
      return { key, name, unit, value, standard: String(this.store.defaultAssumptions()[key]) };
    }),
  );

  protected number(event: Event): number | null {
    const value = (event.target as HTMLInputElement).valueAsNumber;
    return Number.isFinite(value) && value >= 0 ? value : null;
  }
}
