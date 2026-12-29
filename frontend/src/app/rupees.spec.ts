import { rupees } from './rupees';

describe('rupees', () => {
  it('groups digits the Indian way', () => {
    expect(rupees(1234567.5)).toBe('₹12,34,567.50');
    expect(rupees(74135.4)).toBe('₹74,135.40');
    expect(rupees(999)).toBe('₹999.00');
  });
});
