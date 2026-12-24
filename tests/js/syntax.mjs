// Parses every script of the page and of these tests, the way `node --check` does. Exits 1 with each file that
// does not parse.

import { spawnSync } from 'node:child_process';
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../../', import.meta.url));
const files = ['src/ducklet/ui', 'tests/js', 'docs/design'].flatMap((folder) =>
  readdirSync(join(root, folder))
    .filter((name) => /\.m?js$/.test(name))
    .map((name) => join(root, folder, name)),
);
const broken = files.filter((file) => {
  const run = spawnSync(process.execPath, ['--input-type=module', '--check'], {
    input: `// ${file}\n${readFileSync(file, 'utf-8')}`,
    encoding: 'utf-8',
  });
  if (run.status) console.error(`${file}\n${run.stderr}`);
  return run.status !== 0;
});
console.log(
  broken.length ? `FAILED: ${broken.length} of ${files.length} scripts` : `ok: ${files.length} scripts parse`,
);
process.exit(broken.length ? 1 : 0);
