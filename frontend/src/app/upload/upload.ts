import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { Progress } from '../progress/progress';
import { Store } from '../store';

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
  protected readonly dragging = signal(false);
  protected readonly rejected = signal('');

  protected pick(event: Event): void {
    const input = event.target as HTMLInputElement;
    this.add([...(input.files ?? [])]);
    input.value = ''; // so that the same file can be picked again
  }

  protected drop(event: DragEvent): void {
    event.preventDefault();
    this.dragging.set(false);
    if (!this.store.reading()) this.add([...(event.dataTransfer?.files ?? [])]);
  }

  protected over(event: DragEvent): void {
    event.preventDefault();
    this.dragging.set(!this.store.reading());
  }

  protected remove(file: File): void {
    this.store.files.update((files) => files.filter((f) => f !== file));
  }

  protected size(file: File): string {
    return file.size < 1e6 ? `${Math.ceil(file.size / 1e3)} KB` : `${(file.size / 1e6).toFixed(1)} MB`;
  }

  private add(files: File[]): void {
    const problems: string[] = [];
    const good = files.filter((f) => {
      if (!/\.(png|jpe?g|pdf)$/i.test(f.name)) problems.push(`${f.name} is not a PNG, JPG or PDF.`);
      else if (f.size > MAX_FILE_MB * 1024 * 1024) problems.push(`${f.name} is larger than ${MAX_FILE_MB} MB.`);
      else return true;
      return false;
    });
    this.rejected.set(problems.join(' '));
    this.store.files.update((old) => [...old, ...good]);
  }
}
