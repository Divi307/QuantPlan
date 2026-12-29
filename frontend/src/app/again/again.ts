import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialogModule } from '@angular/material/dialog';
import { Store } from '../store';

export type Answer = 'add' | 'new';

/** Asked when files are chosen while there are results already. */
@Component({
  selector: 'app-again',
  imports: [MatButtonModule, MatDialogModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <h2 mat-dialog-title>Add to this calculation, or start a new one?</h2>
    <mat-dialog-content>
      <button type="button" class="option" mat-dialog-close="add">
        <strong>Add drawings</strong>
        <span>Keep {{ kept() }} and your corrections. New drawings of the same building join them.</span>
      </button>
      <button type="button" class="option" mat-dialog-close="new">
        <strong>Start a new calculation</strong>
        <span>Clear the drawings, corrections and bills once you have chosen new files. Your rates stay.</span>
      </button>
    </mat-dialog-content>
    <mat-dialog-actions align="end"><button matButton type="button" mat-dialog-close>Cancel</button></mat-dialog-actions>
  `,
  styles: `
    mat-dialog-content { display: grid; gap: 0.75rem; }
    .option {
      display: grid; gap: 0.125rem; padding: 1rem 1.25rem; border: 1.5px solid var(--ink); background: var(--paper);
      color: var(--ink); font: inherit; line-height: 1.4; text-align: left; cursor: pointer; transition: background-color 150ms;
    }
    .option:hover { background: var(--teal-tint); }
    strong { font-size: 1.125rem; font-weight: 600; }
    span { color: var(--ink-soft); }
  `,
})
export class Again {
  private readonly store = inject(Store);

  protected kept(): string {
    const n = this.store.job()?.sheets.length || this.store.sheets().length;
    return n === 1 ? 'the drawing' : `the ${n} drawings`;
  }
}
