/** A choice of the user that the browser keeps, or `null`. */
export function kept(name: string): string | null {
  try {
    return localStorage.getItem(`aia.${name}`);
  } catch {
    return null;
  }
}

export function keep(name: string, value: string): void {
  try {
    localStorage.setItem(`aia.${name}`, value);
  } catch {
    // The browser keeps nothing: the choice holds until the page is closed.
  }
}
