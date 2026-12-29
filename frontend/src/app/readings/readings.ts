import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatTabsModule } from '@angular/material/tabs';
import { LabelDef, LabelType, SizeField } from '../models';
import { RowKind, Store } from '../store';
import { Work } from '../work/work';

const LOW_CONFIDENCE = 0.7;
const SIZES: Record<LabelType, SizeField[]> = {
  wall: ['thickness_mm', 'height_mm'],
  door: ['width_mm', 'height_mm'],
  window: ['width_mm', 'height_mm'],
  slab: ['thickness_mm'],
  column: ['width_mm', 'thickness_mm', 'height_mm'],
};

/** What Gemma read, beside the drawing it came from. Everything can be corrected. */
@Component({
  selector: 'app-readings',
  imports: [MatButtonModule, MatTabsModule, Work],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './readings.html',
  styleUrl: './readings.scss',
})
export class Readings {
  protected readonly store = inject(Store);
  protected readonly types: LabelType[] = ['wall', 'door', 'window', 'slab', 'column'];
  protected readonly sizeFields: { field: SizeField; name: string }[] = [
    { field: 'thickness_mm', name: 'Thickness' },
    { field: 'height_mm', name: 'Height' },
    { field: 'width_mm', name: 'Width' },
  ];

  protected readonly sheet = this.store.sheet;
  protected readonly walls = computed(() => this.store.walls().filter((r) => r.sheet === this.store.selected()));
  protected readonly openings = computed(() => this.store.openings().filter((r) => r.sheet === this.store.selected()));
  protected readonly slabs = computed(() => this.store.slabs().filter((r) => r.sheet === this.store.selected()));
  protected readonly columns = computed(() => this.store.columns().filter((r) => r.sheet === this.store.selected()));
  protected readonly rooms = computed(() => this.store.rooms().filter((r) => r.sheet === this.store.selected()));
  /** What the wiring counts when no symbols are drawn. */
  protected readonly pointsPerRoom = computed(() => this.store.assumptions()['points_per_room'] ?? this.store.defaultAssumptions()['points_per_room']);
  protected readonly tags = computed(() => Object.entries(this.store.labels()).map(([tag, label]) => ({ tag, label })));
  protected readonly assumedCount = computed(
    () => this.tags().filter(({ label }) => label.assumed.some((f) => f !== 'material')).length,
  );
  protected readonly found = computed(() => {
    const some = (n: number, thing: string) => `${n} ${thing}${n === 1 ? '' : 's'}`;
    const openings = this.openings().reduce((sum, o) => sum + (o.count ?? 0), 0);
    const columns = this.columns().reduce((sum, c) => sum + (c.count ?? 0), 0);
    return [
      some(this.walls().length, 'wall'), `${some(openings, 'opening')} (doors and windows)`, some(this.slabs().length, 'slab'),
      ...(columns ? [some(columns, 'column')] : []),
    ].join(', ') + ` and ${some(this.rooms().length, 'room')}`;
  });
  protected readonly unsureCount = computed(
    () => [...this.walls(), ...this.openings(), ...this.slabs(), ...this.columns(), ...this.rooms()].filter((r) => this.isUnsure(r.confidence)).length,
  );
  protected readonly notes = computed(() => {
    const { scale_note, warnings } = this.store.project()!.extraction;
    return [scale_note, ...warnings].filter(Boolean);
  });

  protected isUnsure(confidence: number): boolean {
    return confidence < LOW_CONFIDENCE;
  }

  protected uses(label: LabelDef, field: SizeField): boolean {
    return SIZES[label.type].includes(field);
  }

  /** The tags to offer for a row; its own tag stays in the list even if the tag's type was changed. */
  protected options(kind: RowKind, current: string): string[] {
    const tags = this.store.tagsFor(kind);
    return tags.includes(current) ? tags : [current, ...tags];
  }

  protected number(event: Event): number | null {
    const value = (event.target as HTMLInputElement).valueAsNumber;
    return Number.isFinite(value) && value >= 0 ? value : null;
  }

  protected setSize(tag: string, field: SizeField, event: Event): void {
    this.store.updateLabel(tag, { [field]: this.number(event) });
  }

  protected text(event: Event): string {
    return (event.target as HTMLSelectElement).value;
  }

  protected kindName(kind: string): string {
    const words = kind.replaceAll('_', ' ');
    return words.charAt(0).toUpperCase() + words.slice(1);
  }
}
