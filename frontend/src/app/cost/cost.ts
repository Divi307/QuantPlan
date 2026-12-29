import { DecimalPipe } from '@angular/common';
import { ChangeDetectionStrategy, Component, ElementRef, afterRenderEffect, computed, inject, linkedSignal } from '@angular/core';
import { RupeesPipe } from '../rupees';
import { pageProblem } from '../pages';
import { Store } from '../store';

const NORM_NAMES: Record<string, string> = {
  bricks_per_m3: 'Bricks per m³ of brickwork',
  mortar_m3_per_m3_brickwork: 'Mortar per m³ of brickwork (m³)',
  mortar_cement_sand_ratio: 'Mortar mix, cement : sand',
  concrete_mix_ratio: 'Concrete mix, cement : sand : aggregate',
  dry_volume_factor_mortar: 'Dry volume factor, mortar',
  dry_volume_factor_concrete: 'Dry volume factor, concrete',
  cement_bag_m3: 'Volume of one cement bag (m³)',
  steel_kg_per_m3_slab: 'Steel per m³ of slab (kg)',
};
const BREAKDOWN: [key: string, name: string, unit: string][] = [
  ['brickwork_gross_m3', 'Brickwork before openings', 'm³'],
  ['openings_deducted_m3', 'Doors and windows deducted', 'm³'],
  ['brickwork_m3', 'Brickwork', 'm³'],
  ['slab_area_m2', 'Slab area', 'm²'],
  ['slab_concrete_m3', 'Slab concrete', 'm³'],
];
const UNITS: Record<string, string> = { m3: 'm³' };

/** The bill, with the total in a title block like the one in the corner of a drawing. */
@Component({
  selector: 'app-cost',
  imports: [DecimalPipe, RupeesPipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './cost.html',
  styleUrl: './cost.scss',
})
export class Cost {
  protected readonly store = inject(Store);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef).nativeElement;

  constructor() {
    // Bring the bill into view when it arrives after Calculate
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
    BREAKDOWN.map(([key, name, unit]) => ({ name, unit, value: this.store.boq()?.breakdown[key] ?? 0 })),
  );
  protected readonly norms = computed(() =>
    Object.entries(this.store.norms()).map(([key, value]) => ({
      name: NORM_NAMES[key] ?? key,
      value: Array.isArray(value) ? value.join(' : ') : String(value),
    })),
  );

  protected unit(unit: string): string {
    return UNITS[unit] ?? unit;
  }
}
