import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog } from '@angular/material/dialog';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { firstValueFrom } from 'rxjs';
import { Progress } from '../progress/progress';
import { Again, Answer } from '../again/again';
import { Chosen, Store, pagesOf } from '../store';

const MAX_FILE_MB = 15;

@Component({
  selector: 'app-upload',
  imports: [MatButtonModule, MatSlideToggleModule, Progress],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './upload.html',
  styleUrl: './upload.scss',
})
export class Upload {
  protected readonly store = inject(Store);
  /** Drawings were sent to Gemma. */
  protected readonly started = computed(() => !!this.store.job()?.sheets.length || !!this.store.project());
  protected readonly dragging = signal(false);
  protected readonly rejected = signal('');
  protected readonly checking = computed(() => this.store.files().some((f) => f.checking));
  private readonly dialog = inject(MatDialog);
  /** The files that are being picked start a new calculation. */
  private fresh = false;

  /** Open a file window. When there are results already, first ask what should happen to them. */
  protected async open(input: HTMLInputElement): Promise<void> {
    this.fresh = false;
    if (this.store.finished()) {
      const answer = await this.ask();
      if (!answer) return;
      this.fresh = answer === 'new'; // nothing is cleared until new files are chosen
    }
    input.click();
  }

  protected pick(event: Event): void {
    const input = event.target as HTMLInputElement;
    this.add([...(input.files ?? [])], this.fresh);
    this.fresh = false;
    input.value = ''; // so that the same file can be picked again
  }

  protected async drop(event: DragEvent): Promise<void> {
    event.preventDefault();
    this.dragging.set(false);
    const files = [...(event.dataTransfer?.files ?? [])];
    if (!files.length) return;
    const answer = this.store.finished() ? await this.ask() : 'add';
    if (answer) this.add(files, answer === 'new');
  }

  private ask(): Promise<Answer | undefined> {
    return firstValueFrom(this.dialog.open<Again, void, Answer>(Again, { width: '34rem' }).afterClosed());
  }

  protected over(event: DragEvent): void {
    event.preventDefault();
    this.dragging.set(true);
  }

  protected remove(item: Chosen): void {
    this.store.files.update((files) => files.filter((f) => f.file !== item.file));
  }

  protected choosePages(item: Chosen, event: Event): void {
    this.store.updateChosen(item.file, { pages: (event.target as HTMLSelectElement).value === 'all' ? null : '' });
  }

  protected typePages(item: Chosen, event: Event): void {
    this.store.updateChosen(item.file, { pages: (event.target as HTMLInputElement).value });
  }

  protected problem(item: Chosen): string {
    return pagesOf(item).problem;
  }

  protected size(file: File): string {
    return file.size < 1e6 ? `${Math.ceil(file.size / 1e3)} KB` : `${(file.size / 1e6).toFixed(1)} MB`;
  }

  private add(files: File[], fresh: boolean): void {
    const problems: string[] = [];
    const good = files.filter((f) => {
      if (!/\.(png|jpe?g|pdf)$/i.test(f.name)) problems.push(`${f.name} is not a PNG, JPG or PDF.`);
      else if (f.size > MAX_FILE_MB * 1024 * 1024) problems.push(`${f.name} is larger than ${MAX_FILE_MB} MB.`);
      else return true;
      return false;
    });
    this.rejected.set(problems.join(' '));
    if (fresh && good.length) this.store.startNew();
    this.store.choose(good);
  }
}
