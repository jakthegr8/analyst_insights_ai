// Writes src/app/core/api.schema.ts: the types of contracts/openapi.yaml.
//
//   npm run api:types    writes the file
//   npm run api:check    fails when the file is not that of the contract
//
// The comments of the generator are left out: they repeat the examples of the contract,
// and the contract is the place to read them.
import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync, writeFileSync } from 'node:fs';

const target = 'src/app/core/api.schema.ts';
const generated = execFileSync('node_modules/.bin/openapi-typescript', ['../contracts/openapi.yaml'], {
  encoding: 'utf8',
  stdio: ['ignore', 'pipe', 'ignore'],
});
const types =
  '// Generated from contracts/openapi.yaml by `npm run api:types`. Do not edit.\n' +
  generated.replace(/^[ \t]*\/\*\*[\s\S]*?\*\/\n/gm, '');

if (process.argv.includes('--check')) {
  if (!existsSync(target) || readFileSync(target, 'utf8') !== types) {
    console.error(`${target} is not that of contracts/openapi.yaml. Run: npm run api:types`);
    process.exit(1);
  }
} else {
  writeFileSync(target, types);
}
