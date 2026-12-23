import type { Page } from '@playwright/test';

const CONTROLS = ['button', 'link', 'textbox', 'combobox', 'listbox', 'checkbox', 'radio'];

/** The relative luminance of WCAG 2 for a colour such as `rgb(255, 255, 255)`. */
function luminance(colour: string): number {
  const [red, green, blue] = (colour.match(/[\d.]+/g) ?? []).map((part) => {
    const value = Number(part) / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
}

function contrast(one: string, other: string): number {
  const [low, high] = [luminance(one), luminance(other)].sort((a, b) => a - b);
  return (high + 0.05) / (low + 0.05);
}

/**
 * The accessibility findings of the page, from what Chrome itself computes: a visible text
 * with a contrast under 4.5 to 1, and a control with no accessible name.
 *
 * shortcut: two rules only. Take axe-core when the lead adds the dependency.
 */
export async function accessibilityFindings(page: Page): Promise<string[]> {
  const chrome = await page.context().newCDPSession(page);
  const found: string[] = [];

  await chrome.send('DOM.enable');
  await chrome.send('CSS.enable');
  const { root } = await chrome.send('DOM.getDocument', { depth: 0 });
  const { nodeIds } = await chrome.send('DOM.querySelectorAll', {
    nodeId: root.nodeId,
    selector: 'body :not(:empty), input, textarea',
  });
  for (const nodeId of nodeIds) {
    // Chrome gives no colour for an element that holds no visible text.
    const { backgroundColors } = await chrome.send('CSS.getBackgroundColors', { nodeId });
    if (!backgroundColors?.length) continue;
    const { computedStyle } = await chrome.send('CSS.getComputedStyleForNode', { nodeId });
    const colour = computedStyle.find(({ name }) => name === 'color')?.value ?? '';
    const lowest = Math.min(...backgroundColors.map((behind) => contrast(colour, behind)));
    if (!(lowest >= 4.5)) {
      const { outerHTML } = await chrome.send('DOM.getOuterHTML', { nodeId });
      found.push(`contrast ${lowest.toFixed(2)}: ${outerHTML.slice(0, 120)}`);
    }
  }

  const { nodes } = await chrome.send('Accessibility.getFullAXTree');
  for (const node of nodes) {
    const role = String(node.role?.value);
    if (!node.ignored && CONTROLS.includes(role) && !node.name?.value) {
      found.push(`no name: ${role}`);
    }
  }
  await chrome.detach();
  return found;
}
