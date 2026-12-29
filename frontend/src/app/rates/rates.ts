import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { Store } from '../store';

const NAMES: Record<string, [name: string, unit: string]> = {
  brick_per_nos: ['Bricks', 'each'],
  cement_per_bag: ['Cement', 'per bag'],
  sand_per_m3: ['Sand', 'per m³'],
  aggregate_per_m3: ['Aggregate', 'per m³'],
  steel_per_kg: ['Steel', 'per kg'],
  door_per_nos: ['Doors', 'each'],
  window_per_nos: ['Windows', 'each'],
};

@Component({
  selector: 'app-rates',
  imports: [MatButtonModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="card">
      <p class="hint">These are placeholder prices. Change them to your local rates, then calculate the cost. All drawings use the same rates.</p>
      <table class="data">
        <thead><tr><th>Material</th><th class="num">Rate (₹)</th><th>Unit</th></tr></thead>
        <tbody>
          @for (row of rows(); track row.key) {
            <tr>
              <td class="plain">{{ row.name }}</td>
              <td><input class="field" type="number" min="0" [attr.aria-label]="'Rate for ' + row.name + ' in rupees'" [value]="row.rate" (input)="change(row.key, $event)" /></td>
              <td class="plain unit">{{ row.unit }}</td>
            </tr>
          }
        </tbody>
      </table>
      @if (!store.tab().priced) {
        <button matButton="filled" type="button" (click)="store.calculate()">Calculate cost</button>
      } @else {
        <p class="hint">The cost below follows every change you make.</p>
      }
    </div>
  `,
  styles: `
    :host { display: grid; gap: 1.5rem; }
    .card { display: grid; gap: 1.5rem; justify-items: start; width: 100%; max-width: 34rem; margin-inline: auto; padding: 1.25rem; background: var(--paper); }
    .unit { padding-left: 0.5rem; color: var(--ink-soft); white-space: nowrap; }
  `,
})
export class Rates {
  protected readonly store = inject(Store);
  protected readonly rows = computed(() =>
    Object.entries(this.store.rates()).map(([key, rate]) => {
      const [name, unit] = NAMES[key] ?? [key, ''];
      return { key, name, unit, rate };
    }),
  );

  protected change(key: string, event: Event): void {
    const value = (event.target as HTMLInputElement).valueAsNumber;
    this.store.setRate(key, Number.isFinite(value) && value >= 0 ? value : null);
  }
}
