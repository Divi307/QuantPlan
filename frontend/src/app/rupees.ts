import { Pipe, PipeTransform } from '@angular/core';

const format = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' });

/** Indian grouping: 1234567.5 -> ₹12,34,567.50 */
export function rupees(amount: number): string {
  return format.format(amount);
}

@Pipe({ name: 'rupees' })
export class RupeesPipe implements PipeTransform {
  transform = rupees;
}
