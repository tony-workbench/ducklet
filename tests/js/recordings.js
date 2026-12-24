// The recorded sessions of the demo: real answers of the server, one file per friend.

import { readdirSync, readFileSync } from 'node:fs';

const folder = new URL('../../docs/demo/recordings/', import.meta.url);
export const RECORDINGS = readdirSync(folder)
  .filter((name) => name.endsWith('.json'))
  .map((name) => JSON.parse(readFileSync(new URL(name, folder), 'utf-8')));
