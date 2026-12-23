import { formatDate } from '@angular/common';
import { Pipe, PipeTransform } from '@angular/core';

/**
 * A date of the API in UTC: `26 Sep 2025`, or with `time` `26 Sep 2025, 09:15 UTC`.
 *
 * The date pipe of Angular reads a value with no time ("2025-09-25") as local midnight, which
 * is another UTC day in some time zones. `new Date` reads it as UTC.
 */
@Pipe({ name: 'aiaUtc', standalone: false })
export class UtcPipe implements PipeTransform {
  transform(value: string | null, time?: 'time'): string {
    if (!value) return '';
    const format = time ? "d MMM yyyy, HH:mm 'UTC'" : 'd MMM yyyy';
    return formatDate(new Date(value), format, 'en-US', 'UTC');
  }
}
