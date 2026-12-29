import { TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { Api } from '../api';
import { SheetProgress } from '../models';
import { Store } from '../store';
import { Progress } from './progress';

const sheet = (over: Partial<SheetProgress>): SheetProgress => ({
  name: 'a.png', state: 'reading', percent: 0, activity: '', found: { tags: 0, walls: 0, openings: 0, slabs: 0 }, ...over,
});

describe('Progress', () => {
  it('shows the overall percent and what Gemma is reading on each sheet', async () => {
    TestBed.configureTestingModule({ providers: [{ provide: Api, useValue: { defaults: () => of({ rates: {}, norms: {} }) } }] });
    TestBed.inject(Store).job.set({
      status: 'running', project: null, error: '',
      sheets: [
        sheet({ state: 'done', percent: 100, activity: 'Read' }),
        sheet({
          name: 'b.png', percent: 52, activity: 'Reading walls: W1, 9000 mm',
          found: { tags: 6, walls: 1, openings: 0, slabs: 0 },
        }),
      ],
    });
    const fixture = TestBed.createComponent(Progress);
    await fixture.whenStable();
    const text = (fixture.nativeElement as HTMLElement).textContent!.replace(/\s+/g, ' ');
    expect(text).toContain('76%');
    expect(text).toContain('1 of 2 sheets done');
    expect(text).toContain('6 tags, 1 wall');
    expect(text).toContain('Reading walls: W1, 9000 mm');
    fixture.destroy();
  });
});
