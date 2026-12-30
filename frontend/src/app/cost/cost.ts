import { DecimalPipe } from '@angular/common';
import { ChangeDetectionStrategy, Component, ElementRef, afterRenderEffect, computed, inject, linkedSignal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatTabsModule } from '@angular/material/tabs';
import { byWork } from '../bills';
import { BREAKDOWN, MODULES, NORMS, RATES, unitName } from '../names';
import { RupeesPipe } from '../rupees';
import { pageProblem } from '../pages';
import { Rates } from '../rates/rates';
import { Store } from '../store';

/** The bill, with the total in a title block like the one in the corner of a drawing. */
@Component({
  selector: 'app-cost',
  imports: [DecimalPipe, MatButtonModule, MatTabsModule, Rates, RupeesPipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './cost.html',
  styleUrl: './cost.scss',
})
export class Cost {
  protected readonly store = inject(Store);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef).nativeElement;

  constructor() {
    // Bring the bill into view when it arrives after the total was asked for
    afterRenderEffect(() => {
      if (!this.store.billRequested() || !(this.store.boq() || this.store.costError())) return;
      this.store.billRequested.set(false);
      this.host.scrollIntoView();
    });
  }

  /** The chosen file; null for the combined bill. */
  protected readonly file = computed(() => {
    const bill = this.store.bill();
    return bill === 'all' ? null : (this.store.billFiles().find((f) => f.file === bill.file) ?? null);
  });
  /** The page number as typed. */
  protected readonly page = linkedSignal(() => {
    const bill = this.store.bill();
    return bill === 'all' || bill.page === null ? '' : String(bill.page);
  });
  protected readonly pageProblem = computed(() => {
    const file = this.file();
    if (!file?.pages || !this.page().trim()) return '';
    const numbers = (sheets: { page: number | null }[]) => sheets.map((s) => s.page!);
    return pageProblem(this.page(), file.pages, numbers(file.sheets), numbers(file.calculated));
  });

  protected chooseFile(event: Event): void {
    const index = Number((event.target as HTMLSelectElement).value);
    this.store.showBillFor(index < 0 ? 'all' : { file: this.store.billFiles()[index].file, page: null });
  }

  /** An empty field means all calculated pages. A wrong page keeps the bill as it is. */
  protected choosePage(event: Event): void {
    const text = (event.target as HTMLInputElement).value;
    this.page.set(text);
    if (!this.pageProblem()) this.store.showBillFor({ file: this.file()!.file, page: text.trim() ? Number(text) : null });
    if (this.page() !== text) this.page.set(text);
  }

  protected readonly breakdown = computed(() =>
    BREAKDOWN.filter(([key]) => key in (this.store.boq()?.breakdown ?? {})).map(([key, name, unit]) => ({
      name, unit, value: this.store.boq()!.breakdown[key],
    })),
  );
  protected readonly work = computed(() => byWork(this.store.boq()!));
  /** "3 of 4 drawings calculated", while the combined bill is not complete. */
  protected readonly incomplete = computed(() => {
    const [done, all] = [this.store.pricedSheets().length, this.store.billable()];
    return this.store.bill() === 'all' && done < all ? `${done} of ${all} drawings are in the total` : '';
  });
  protected readonly norms = computed(() =>
    Object.entries(this.store.norms()).map(([key, value]) => ({
      name: NORMS[key] ?? key,
      value: Array.isArray(value) ? value.join(' : ') : String(value),
    })),
  );

  /** The rate that belongs to a line of the bill. */
  protected readonly rateKey = (item: string): string => Object.keys(RATES).find((key) => RATES[key][0] === item) ?? '';

  protected setRate(item: string, event: Event): void {
    const value = (event.target as HTMLInputElement).valueAsNumber;
    this.store.setRate(this.rateKey(item), Number.isFinite(value) && value >= 0 ? value : null);
  }

  protected readonly unit = unitName;
  protected readonly nameOf = (module: keyof typeof MODULES): string => MODULES[module][0];
}
