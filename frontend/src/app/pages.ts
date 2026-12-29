export interface PageChoice {
  pages: number[];
  /** What is wrong with the text; empty if it can be used. */
  problem: string;
}

const count = (total: number) => `This PDF has ${total} ${total === 1 ? 'page' : 'pages'}`;

/** Pages written as "1-3, 5", for a PDF with `total` pages. */
export function parsePages(text: string, total: number): PageChoice {
  const bad = (problem: string): PageChoice => ({ pages: [], problem });
  const parts = text.split(',').map((part) => part.trim()).filter(Boolean);
  if (!parts.length) return bad(total > 1 ? `Enter pages from 1 to ${total}, such as 1-2.` : 'Enter page 1.');

  const pages = new Set<number>();
  for (const part of parts) {
    const match = /^(\d+)(?:\s*[-–]\s*(\d+))?$/.exec(part);
    if (!match) return bad(`“${part}” is not a page. Write pages like 1-3, 5.`);
    const from = Number(match[1]);
    const to = Number(match[2] ?? match[1]);
    if (from < 1 || to < 1) return bad('Pages start at 1.');
    if (from > to) return bad(`Write ${to}-${from} instead of ${from}-${to}.`);
    if (to > total) return bad(`${count(total)}, so there is no page ${from > total ? from : to}.`);
    for (let page = from; page <= to; page++) pages.add(page);
  }
  return { pages: [...pages].sort((a, b) => a - b), problem: '' };
}

/** Why the bill of one page of a PDF can't be shown; empty if it can. */
export function pageProblem(text: string, total: number, read: number[], calculated: number[]): string {
  const page = Number(text.trim());
  if (!/^\d+$/.test(text.trim())) return `Enter one page from 1 to ${total}.`;
  if (page < 1) return 'Pages start at 1.';
  if (page > total) return `${count(total)}, so there is no page ${page}.`;
  if (!read.includes(page)) return `Page ${page} has not been read.`;
  if (!calculated.includes(page)) return `Page ${page} is not calculated yet. Open its tab and press Calculate cost.`;
  return '';
}
