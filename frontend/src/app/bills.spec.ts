import { addBills, byWork } from './bills';
import { Boq } from './models';

const bill = (bricks: number, amount: number, total: number): Boq => ({
  items: [{ item: 'Bricks', unit: 'nos', qty: bricks, rate: 8, amount: bricks * 8 }],
  works: [{ module: 'brickwork', group: 'Structure', measure: 2, unit: 'm3', amount }],
  breakdown: { brickwork_m3: 2 },
  total_cost: total,
});

describe('bills', () => {
  it('adds bills line by line', () => {
    const one = bill(10, 79.5, 451035);
    const other = { ...bill(5, 39.25, 593384.2), items: [...bill(5, 0, 0).items, { item: 'Doors', unit: 'nos', qty: 1, rate: 6000, amount: 6000 }] };
    const sum = addBills([one, other, bill(1, 8, 623218.95), bill(1, 8, 623218.95)]);
    expect(sum.total_cost).toBe(2290857.1);
    expect(sum.items.map((i) => [i.item, i.qty, i.amount])).toEqual([['Bricks', 17, 136], ['Doors', 1, 6000]]);
    expect(sum.works[0]).toMatchObject({ measure: 8, amount: 134.75 });
    expect(sum.breakdown).toEqual({ brickwork_m3: 8 });
    expect(one.items[0].qty).toBe(10);
  });

  it('shows the rounding, so that the work adds up to the total', () => {
    const { groups, rounding } = byWork(bill(10, 79.5, 80));
    expect(groups.map((g) => [g.name, g.amount])).toEqual([['Structure', 79.5]]);
    expect(rounding).toBe(0.5);
  });
});
