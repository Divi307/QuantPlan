import { Boq, ModuleName, WorkItem } from './models';

const paise = (x: number) => Math.round(x * 100) / 100;

/** One bill for several drawings: every line is the sum of the drawings' lines, so the total is too. */
export function addBills(bills: Boq[]): Boq {
  const items = new Map<string, Boq['items'][number]>();
  const works = new Map<ModuleName, WorkItem>();
  const breakdown: Record<string, number> = {};
  for (const bill of bills) {
    for (const i of bill.items) {
      const sum = items.get(i.item);
      items.set(i.item, sum ? { ...sum, qty: sum.qty + i.qty, amount: paise(sum.amount + i.amount) } : i);
    }
    for (const w of bill.works) {
      const sum = works.get(w.module);
      works.set(w.module, sum ? { ...sum, measure: sum.measure + w.measure, amount: paise(sum.amount + w.amount) } : w);
    }
    for (const [key, value] of Object.entries(bill.breakdown)) breakdown[key] = (breakdown[key] ?? 0) + value;
  }
  return {
    items: [...items.values()],
    works: [...works.values()],
    breakdown,
    total_cost: paise(bills.reduce((sum, b) => sum + b.total_cost, 0)),
  };
}

/** The bill by kind of work. `rounding` is what buying whole bricks, bags and so on adds. */
export function byWork(boq: Boq): { groups: { name: string; works: WorkItem[]; amount: number }[]; rounding: number } {
  const groups = GROUPS.map((name) => {
    const works = boq.works.filter((w) => w.group === name);
    return { name, works, amount: paise(works.reduce((sum, w) => sum + w.amount, 0)) };
  }).filter((g) => g.works.length);
  return { groups, rounding: paise(boq.total_cost - groups.reduce((sum, g) => sum + g.amount, 0)) };
}
const GROUPS = ['Structure', 'Doors and windows', 'Finishes', 'Electrical'];
