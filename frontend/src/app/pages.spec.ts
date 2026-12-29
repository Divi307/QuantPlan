import { pageProblem, parsePages } from './pages';

describe('parsePages', () => {
  it('reads single pages and ranges, in order and once each', () => {
    expect(parsePages('5, 1-3,2', 6)).toEqual({ pages: [1, 2, 3, 5], problem: '' });
  });

  it.each([
    ['', 'Enter pages from 1 to 4, such as 1-2.'],
    ['two', '“two” is not a page. Write pages like 1-3, 5.'],
    ['1.5', '“1.5” is not a page. Write pages like 1-3, 5.'],
    ['-1', '“-1” is not a page. Write pages like 1-3, 5.'],
    ['0', 'Pages start at 1.'],
    ['3-1', 'Write 1-3 instead of 3-1.'],
    ['7', 'This PDF has 4 pages, so there is no page 7.'],
    ['2-9999999999', 'This PDF has 4 pages, so there is no page 9999999999.'],
  ])('refuses "%s"', (text, problem) => {
    expect(parsePages(text, 4)).toEqual({ pages: [], problem });
  });
});

describe('pageProblem', () => {
  it.each([
    ['2', ''],
    ['', 'Enter one page from 1 to 4.'],
    ['1-2', 'Enter one page from 1 to 4.'],
    ['0', 'Pages start at 1.'],
    ['9', 'This PDF has 4 pages, so there is no page 9.'],
    ['4', 'Page 4 has not been read.'],
    ['3', 'Page 3 is not calculated yet. Open its tab and press Calculate cost.'],
  ])('checks "%s"', (text, problem) => {
    expect(pageProblem(text, 4, [1, 2, 3], [1, 2])).toBe(problem);
  });
});
