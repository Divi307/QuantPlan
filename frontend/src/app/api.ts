import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { Service, inject } from '@angular/core';
import { Observable } from 'rxjs';
import { Boq, Defaults, QuantitiesRequest, ReadJob } from './models';

@Service()
export class Api {
  private readonly http = inject(HttpClient);

  defaults(): Observable<Defaults> {
    return this.http.get<Defaults>('/defaults');
  }

  pdfPages(file: File): Observable<{ pages: number }> {
    const form = new FormData();
    form.append('file', file, file.name);
    return this.http.post<{ pages: number }>('/pdf', form);
  }

  /** Queue drawings, in a new job or in the one that is given. `pages`: for every file the PDF pages, or [] for all. */
  read(files: File[], pages: number[][], review: boolean, jobId: string): Observable<{ job_id: string }> {
    const form = new FormData();
    files.forEach((file) => form.append('files', file, file.name));
    form.append('review', String(review));
    form.append('job_id', jobId);
    form.append('pages', JSON.stringify(pages));
    return this.http.post<{ job_id: string }>('/read', form);
  }

  job(id: string): Observable<ReadJob> {
    return this.http.get<ReadJob>(`/jobs/${id}`);
  }

  removeSheet(jobId: string, sheetId: string): Observable<ReadJob> {
    return this.http.delete<ReadJob>(`/jobs/${jobId}/sheets/${sheetId}`);
  }

  quantities(request: QuantitiesRequest): Observable<Boq> {
    return this.http.post<Boq>('/quantities', request);
  }
}

/** A message for the user: the backend's own words when it sent some. */
export function messageOf(error: unknown): string {
  if (error instanceof HttpErrorResponse) {
    if (typeof error.error?.detail === 'string') return error.error.detail;
    if (error.status === 0 || error.status === 504) {
      return "The server can't be reached. Check your connection, then try again.";
    }
    return `The server failed with error ${error.status}. Try again.`;
  }
  return error instanceof Error ? error.message : String(error);
}
