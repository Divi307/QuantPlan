import { ComponentFixture, TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { Api } from '../api';
import { Store } from '../store';
import { Review } from './review';

describe('Review', () => {
  let fixture: ComponentFixture<Review>;
  let store: Store;
  const arrow = (name: string): HTMLButtonElement => fixture.nativeElement.querySelector(`.arrow[aria-label^="${name}"]`);
  const confirm = (): HTMLButtonElement => fixture.nativeElement.querySelector('.confirm');

  beforeEach(async () => {
    // jsdom has no animations
    Element.prototype.animate = vi.fn(() => ({ finished: Promise.resolve() }) as unknown as Animation);
    const api = { defaults: () => of({ rates: { brick_per_nos: 8 }, norms: {}, assumptions: {}, standard_sizes: { column: {} } }), quantities: () => of({ items: [], works: [], breakdown: {}, total_cost: 1 }) };
    TestBed.configureTestingModule({ providers: [{ provide: Api, useValue: api }] });
    store = TestBed.inject(Store);
    store.project.set({
      extraction: { scale_note: '', warnings: [], walls: [], openings: [], slabs: [], columns: [], rooms: [] },
      file_labels: { 'a.png': {}, 'b.png': {} },
      sheets: ['a.png', 'b.png'].map((name) => ({ id: name, name, file: name, page: null, pages: null, kind: 'floor_plan', summary: '', steps: [], work: [], floor_level: 'unknown', electrical_points: null, image: '' })),
    });
    store.walls.set(['a.png', 'b.png'].map((sheet, id) => ({ id, label: 'W1', length_mm: 5000, source_text: '', confidence: 1, sheet })));
    store.selected.set('a.png');
    fixture = TestBed.createComponent(Review);
    await fixture.whenStable();
  });

  it('goes from plan to plan with the arrows', async () => {
    expect([arrow('No previous').disabled, arrow('Next plan: b.png').disabled]).toEqual([true, false]);
    arrow('Next').click();
    await fixture.whenStable();
    expect(store.selected()).toBe('b.png');
    expect([arrow('Previous plan: a.png').disabled, arrow('No next').disabled]).toEqual([false, true]);
    expect(fixture.nativeElement.querySelectorAll('app-readings').length).toBe(1);
    arrow('Previous').click();
    await fixture.whenStable();
    expect(store.selected()).toBe('a.png');
  });

  it('asks for the rates the first time, and is gone when everything is in the total', async () => {
    expect(confirm().textContent).toContain('All 2 readings are correct');
    confirm().click();
    expect([store.ratesAsked(), store.pending().length]).toEqual(['open', 2]);
    store.accept();
    await fixture.whenStable();
    expect(confirm()).toBeNull();
  });
});
