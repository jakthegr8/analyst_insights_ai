import { InputName, NavInput, NavModel } from '../core/api.types';

/** How an input is typed: one value, one for each year, or either of the two. */
type Way = 'one' | 'years' | 'either';

export const CURRENCIES: Record<NavModel['currency'], string> = {
  USD: 'US$',
  CAD: 'C$',
  AUD: 'A$',
  GBP: '£',
  EUR: '€',
};
export const UNITS: Record<NavModel['unit'], { one: string; more: string }> = {
  lb: { one: 'pound', more: 'pounds' },
  oz: { one: 'ounce', more: 'ounces' },
  t: { one: 'tonne', more: 'tonnes' },
  kg: { one: 'kilogram', more: 'kilograms' },
};

const WAYS: Record<InputName, Way> = {
  output: 'years',
  price: 'either',
  unit_cost: 'either',
  capital_spending: 'years',
  tax_rate: 'one',
  discount_rate: 'one',
  net_debt: 'one',
  shares: 'one',
};

export function wayOf(name: InputName): Way {
  return WAYS[name];
}

/** The name and the unit of an input, in the words of its model. */
export function inputText(model: NavModel, name: InputName): { label: string; unit: string } {
  const money = CURRENCIES[model.currency];
  const unit = UNITS[model.unit];
  const forOne = `${money} ${/^[aeiou]/.test(unit.one) ? 'an' : 'a'} ${unit.one}`;
  const texts: Record<InputName, { label: string; unit: string }> = {
    output: { label: 'Payable output', unit: `Million ${unit.more}` },
    price: { label: `${model.metal} price`, unit: forOne },
    unit_cost: { label: 'Operating cost', unit: forOne },
    capital_spending: { label: 'Capital spending', unit: `${money} million` },
    tax_rate: { label: 'Tax rate', unit: 'Percent' },
    discount_rate: { label: 'Discount rate', unit: 'Percent' },
    net_debt: { label: 'Net debt', unit: `${money} million, negative for net cash` },
    shares: { label: 'Diluted shares', unit: 'Million' },
  };
  return texts[name];
}

/**
 * The number that the user typed. `null`: the field is empty. `undefined`: the text is no number.
 * A comma counts only between groups of three digits: "4,50" is refused and not read as 450.
 */
export function numberOf(text: string): number | null | undefined {
  const plain = text.trim().replace(/^[−–]/, '-');
  if (!plain) return null;
  if (!/^-?(\d+|\d{1,3}(,\d{3})+)?(\.\d+)?$/.test(plain) || !/\d/.test(plain)) return undefined;
  return Number(plain.replaceAll(',', ''));
}

/** Why a value cannot stand for an input, or an empty text. */
export function problemOf(name: InputName, values: (number | null | undefined)[]): string {
  if (values.includes(undefined)) return 'Type a number, such as 1250 or 4.5.';
  const given = values.filter((value) => value != null);
  if (name === 'net_debt') return '';
  if (given.some((value) => value < 0)) return 'Type a number that is not below zero.';
  const some = name === 'discount_rate' || name === 'shares';
  if (some && given.includes(0)) return 'Type a number above zero.';
  if ((name === 'tax_rate' || name === 'discount_rate') && given.some((value) => value > 100)) {
    return 'Type a percentage up to 100.';
  }
  return '';
}

/** A number as a field holds it, with no groups. */
export function plain(value: number | null | undefined): string {
  return value == null ? '' : String(value);
}

/** A number as the page shows it, with a true minus. */
export function shown(value: number | null | undefined, digits?: number): string {
  if (value == null) return '–';
  const text = value.toLocaleString('en-US', {
    minimumFractionDigits: digits ?? 0,
    maximumFractionDigits: digits ?? 4,
  });
  return /^-[0.,]*$/.test(text) ? text.slice(1) : text.replace('-', '−');
}

/** The years with one value in a row as one line: "2029–35", "45". */
export function yearRanges(
  values: (number | null)[],
  firstYear: number,
): { years: string; value: number | null }[] {
  const ranges: { from: number; to: number; value: number | null }[] = [];
  values.forEach((value, at) => {
    const last = ranges.at(-1);
    if (last && last.value === value) last.to = firstYear + at;
    else ranges.push({ from: firstYear + at, to: firstYear + at, value });
  });
  return ranges.map(({ from, to, value }) => ({
    years:
      from === to
        ? `${from}`
        : `${from}–${Math.floor(from / 100) === Math.floor(to / 100) ? String(to).slice(2) : to}`,
    value,
  }));
}

/** One value for all years or one for each: the value of each year. */
export function eachYear(values: (number | null)[], years: number): (number | null)[] {
  return values.length === 1 ? Array<number | null>(years).fill(values[0]) : values;
}

/** The note behind the value of an input was deleted: the value waits for the owner. */
export function lostSource({ state, source, proposals }: NavInput): boolean {
  return state === 'proposed' && !proposals.length && !!source && !source.quote;
}

/** What an input that waits asks of the owner. */
export function taskOf(input: NavInput): string {
  if (input.proposals.length > 1) return `choose one of ${input.proposals.length} values`;
  return input.state === 'proposed' ? 'check it' : 'type it';
}

/** The digits after the point for a row or a table of figures: none for large ones. */
export function digitsOf(values: (number | null)[]): number {
  const most = Math.max(0, ...values.map((value) => Math.abs(value ?? 0)));
  return most >= 100 ? 0 : most >= 10 ? 1 : 2;
}

/** The values of an input, or a blank for each year. */
export function valuesOf(model: NavModel, name: InputName): (number | null)[] {
  return model.inputs.find((input) => input.name === name)?.values ?? [null];
}
