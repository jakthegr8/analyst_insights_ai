import { readdirSync, readFileSync } from 'node:fs';
import { dirname, join, relative, resolve } from 'node:path';

import { expect, test } from '@playwright/test';

// The owner may remove one of the two views. This test opens no browser: it reads the code, and
// keeps each view apart from the other (docs/specs/09-web-ui.md, "Each view can be removed").

const APP = 'src/app';
const CLASSIC = ['ask'];
const CHAT = ['chat', 'core/chat-frame'];
/** The files that use the view setting or the switch: they know that there are two views. */
const BOTH_EXIST = [
  'app-routing.module.ts',
  'core/core.module.ts',
  'core/view-switch.component.ts',
  'core/shell/shell.component.ts',
  'core/shell/shell.component.html',
  'core/chat-frame/chat-frame.component.html',
  'report/report.component.ts',
];

/** The code files of the application, without the tests, as paths under `src/app`. */
function code(folder = APP): string[] {
  return readdirSync(folder, { withFileTypes: true }).flatMap((entry) => {
    const path = join(folder, entry.name);
    if (entry.isDirectory()) return code(path);
    return /\.(ts|html|css)$/.test(entry.name) && !entry.name.endsWith('.spec.ts')
      ? [relative(APP, path)]
      : [];
  });
}

/** The files that a file names with a relative path: imports, templates and style files. */
function uses(file: string): string[] {
  const text = readFileSync(join(APP, file), 'utf8');
  return [...text.matchAll(/['"](\.{1,2}\/[^'"]+)['"]/g)].map(([, path]) =>
    relative(APP, resolve(dirname(join(APP, file)), path)),
  );
}

const within = (folders: string[]) => (file: string) =>
  folders.some((folder) => file.startsWith(`${folder}/`));

/** "file -> used file" for every use by the files of `from` of a file of `of`. */
function crossings(from: string[], of: string[]): string[] {
  return code()
    .filter(within(from))
    .flatMap((file) =>
      uses(file)
        .filter(within(of))
        .map((used) => `${file} -> ${used}`),
    );
}

test('A view does not use the other view: no import between the classic and the chat view', () => {
  expect(code().filter(within(CLASSIC)).length).toBeGreaterThan(0);
  expect(code().filter(within(CHAT)).length).toBeGreaterThan(0);
  expect(crossings(CLASSIC, CHAT)).toEqual([]);
  expect(crossings(CHAT, CLASSIC)).toEqual([]);
});

test('A view does not use the other view: only the named files know the view setting', () => {
  const knows = code().filter((file) => {
    const text = readFileSync(join(APP, file), 'utf8');
    return /view\.service|view-switch\.component|<aia-view-switch/.test(text);
  });
  expect(knows.sort()).toEqual([...BOTH_EXIST].sort());
});
