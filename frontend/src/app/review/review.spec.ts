import { ComponentFixture, TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { Api } from '../api';
import { Store } from '../store';
import { Review } from './review';

describe('Review', () => {
  let fixture: ComponentFixture<Review>;
  let store: Store;
  const arrow = (name: string): HTMLButtonElement => fixture.nativeElement.querySelector(`.arrow[aria-label^="${name}"]`);
  const slide = (index: number): HTMLElement => fixture.nativeElement.querySelectorAll('.slide')[index];

  beforeEach(async () => {
    // jsdom has no animations
    Element.prototype.animate = vi.fn(() => ({ finished: Promise.resolve() }) as unknown as Animation);
    const api = { defaults: () => of({ rates: { brick_per_nos: 8 }, norms: {}, assumptions: {}, standard_sizes: { column: {} } }), quantities: () => of({ items: [], works: [], breakdown: {}, total_cost: 1 }) };
    TestBed.configureTestingModule({ providers: [{ provide: Api, useValue: api }] });
    store = TestBed.inject(Store);
    store.project.set({
      extraction: { scale_note: '', warnings: [], walls: [], openings: [], slabs: [], columns: [], rooms: [] },
      file_labels: { 'a.png': {} },
      sheets: [{ id: 'a', name: 'a.png', file: 'a.png', page: null, pages: null, kind: 'floor_plan', summary: '', steps: [], work: [], floor_level: 'unknown', electrical_points: null, image: '' }],
    });
    store.walls.set([{ id: 1, label: 'W1', length_mm: 5000, source_text: '', confidence: 1, sheet: 'a.png' }]);
    store.selected.set('a.png');
    fixture = TestBed.createComponent(Review);
    await fixture.whenStable();
  });

  it('opens the right arrow only after the readings are confirmed', async () => {
    expect(arrow('Back').disabled).toBe(true);
    expect(arrow('Next').disabled).toBe(true);
    fixture.nativeElement.querySelector('input[type=checkbox]').click();
    await fixture.whenStable();
    expect(store.tab().confirmed).toBe(true);
    expect(arrow('Next').disabled).toBe(false);
  });

  it('moves with the arrows, and only the visible slide can be used', async () => {
    store.updateTab({ confirmed: true });
    await fixture.whenStable();
    expect([slide(0).inert, slide(1).inert]).toEqual([false, true]);

    arrow('Next').click();
    await fixture.whenStable();
    expect(store.tab().step).toBe(1);
    expect([slide(0).inert, slide(1).inert]).toEqual([true, false]);
    expect(arrow('Next').disabled).toBe(true);

    arrow('Back').click();
    await fixture.whenStable();
    expect(store.tab().step).toBe(0);
  });

  it('stays on the rates after Calculate', async () => {
    store.updateTab({ confirmed: true, step: 1 });
    await fixture.whenStable();
    [...fixture.nativeElement.querySelectorAll('app-rates button')].find((b) => b.textContent.includes('Calculate cost')).click();
    await fixture.whenStable();
    expect(store.tab().priced).toBe(true);
    expect(store.tab().step).toBe(1);
  });
});
