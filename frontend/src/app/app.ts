import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { Cost } from './cost/cost';
import { Notices } from './notices/notices';
import { Rates } from './rates/rates';
import { SheetsNav } from './sheets-nav/sheets-nav';
import { Review } from './review/review';
import { RupeesPipe } from './rupees';
import { Store } from './store';
import { Upload } from './upload/upload';

@Component({
  selector: 'app-root',
  imports: [Upload, SheetsNav, Review, Rates, Cost, Notices, RupeesPipe],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <header>
      <div class="bar">
        <h1>QuantPlan</h1>
        @if (store.boq(); as boq) {
          <a class="total" href="#cost" (click)="toCost($event)"><span>Cost of {{ store.boqName() }}</span> <strong>{{ boq.total_cost | rupees }}</strong></a>
        } @else {
          <p>Quantities and cost from building drawings</p>
        }
      </div>
      <app-notices />
    </header>
    <main>
      <app-upload />
      @if (store.project()) {
        <section>
          <h2>What Gemma read</h2>
          <app-sheets-nav />
          <app-review />
        </section>
        @if (store.ratesAsked() === 'open') {
          <section id="rates" animate.enter="appear">
            <h2>Your rates</h2>
            <app-rates />
          </section>
        }
        @if (store.payloads().length) {
          <app-cost id="cost" />
        }
      }
    </main>
  `,
  styles: `
    header { position: sticky; top: 0; z-index: 10; background: var(--ink); color: #fff; }
    .bar {
      display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 0 1.5rem;
      max-width: 88rem; margin: 0 auto; padding: 0.75rem 1.5rem;
    }
    h1 { font-size: 1.5rem; font-weight: 700; letter-spacing: -0.02em; line-height: 1.4; }
    p { color: #c9d8e2; }
    .total { color: #fff; text-decoration: none; font-variant-numeric: tabular-nums; }
    .total { display: flex; align-items: baseline; min-width: 0; }
    .total span { max-width: 24rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .total strong { font-size: 1.25rem; font-weight: 600; margin-left: 0.375rem; }
    .total:hover { text-decoration: underline; }
    .total:focus-visible { outline-color: #fff; }
    main { display: grid; gap: 3.5rem; max-width: 88rem; margin: 0 auto; padding: 2.5rem 1.5rem 5rem; }
    main > * { min-width: 0; }
    h2 { margin-bottom: 1rem; }
    #rates { scroll-margin-top: 5rem; }
    .appear { animation: appear 450ms cubic-bezier(0.65, 0, 0.35, 1); }
    @keyframes appear { from { opacity: 0; transform: translateY(-1rem); } }
    #cost { scroll-margin-top: 5rem; }
    @media (max-width: 600px) {
      .bar { flex-wrap: nowrap; padding: 0.5rem 1rem; }
      main { padding: 1.5rem 1rem 3rem; gap: 2.5rem; }
    }
  `,
})
export class App {
  protected readonly store = inject(Store);

  protected toCost(event: Event): void {
    event.preventDefault();
    document.getElementById('cost')?.scrollIntoView();
  }
}
