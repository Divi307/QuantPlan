import { TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { Api } from '../api';
import { SheetProgress } from '../models';
import { Store } from '../store';
import { Progress } from './progress';

const sheet = (over: Partial<SheetProgress>): SheetProgress => ({
  id: over.name ?? 'a.png', name: 'a.png', file: 'a.png', page: null, pages: null, error: '', state: 'reading', percent: 0, activity: '', found: { tags: 0, walls: 0, openings: 0, slabs: 0 }, ...over,
});

describe('Progress', () => {
  it('shows the overall percent and what Gemma is reading on each sheet', async () => {
    TestBed.configureTestingModule({ providers: [{ provide: Api, useValue: { defaults: () => of({ rates: {}, norms: {}, assumptions: {}, standard_sizes: { column: {} } }) } }] });
    TestBed.inject(Store).job.set({
      status: 'running', project: null,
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
    expect(text).toContain('1 of 2 drawings done');
    expect(text).toContain('6 tags, 1 wall');
    expect(text).toContain('Reading walls: W1, 9000 mm');
    fixture.destroy();
  });

  it('gives the reason below a drawing that could not be read, and lets the user remove any drawing', async () => {
    const remove = vi.fn();
    TestBed.configureTestingModule({ providers: [{ provide: Api, useValue: { defaults: () => of({ rates: {}, norms: {}, assumptions: {}, standard_sizes: { column: {} } }) } }] });
    const store = TestBed.inject(Store);
    store.remove = remove;
    const slow = sheet({ state: 'failed', activity: 'Could not be read', error: 'Gemma took longer than 5 minutes.' });
    const waiting = sheet({ name: 'b.png', state: 'waiting' });
    store.job.set({ status: 'running', project: null, sheets: [slow, waiting] });
    const fixture = TestBed.createComponent(Progress);
    await fixture.whenStable();
    const page = fixture.nativeElement as HTMLElement;
    expect(page.querySelector('.failed .activity')!.textContent).toBe('Could not be read: Gemma took longer than 5 minutes.');
    page.querySelector<HTMLButtonElement>('[aria-label="Remove b.png"]')!.click();
    expect(remove).toHaveBeenCalledWith(waiting);
    fixture.destroy();
  });
});
