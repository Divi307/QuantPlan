import { DecimalPipe } from '@angular/common';
import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { RupeesPipe } from '../rupees';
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
