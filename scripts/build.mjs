import { rollup } from 'rollup';
import config from '../rollup.config.js';

const bundle = await rollup(config);
try {
  await bundle.write(config.output);
} finally {
  await bundle.close();
}
console.log('Production bundle written to dist/.');
// The TypeScript plugin can retain watcher handles. All output and cleanup have
// completed at this point, so the command can exit without waiting for them.
process.exit(0);
