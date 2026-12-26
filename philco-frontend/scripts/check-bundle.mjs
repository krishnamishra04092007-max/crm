import { execSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, '..');
const distDir = path.join(rootDir, 'dist');

console.log('Building Philco frontend in API mode (VITE_DATA_MODE=api)...');
execSync('npm run build', {
  cwd: rootDir,
  stdio: 'inherit',
  env: {
    ...process.env,
    VITE_DATA_MODE: 'api',
    VITE_API_BASE_URL: process.env.VITE_API_BASE_URL || 'http://localhost:8001/api/philco',
  },
});

if (!fs.existsSync(distDir)) {
  console.error('ERROR: dist/ directory not found after build.');
  process.exit(1);
}

const forbidden = ['12345678', 'lawFirmDataset'];

function walk(dir) {
  const results = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      results.push(...walk(full));
    } else if (/\.(js|mjs|css|html|json)$/i.test(entry.name)) {
      results.push(full);
    }
  }
  return results;
}

const files = walk(distDir);
const violations = [];

for (const file of files) {
  const content = fs.readFileSync(file, 'utf8');
  for (const token of forbidden) {
    if (content.includes(token)) {
      violations.push({ file: path.relative(rootDir, file), token });
    }
  }
}

if (violations.length > 0) {
  console.error('ERROR: Forbidden mock strings found in API-mode production bundle:');
  for (const v of violations) {
    console.error(`  - ${v.file}: contains "${v.token}"`);
  }
  process.exit(1);
}

console.log(`OK: Scanned ${files.length} build artifact(s); no mock credentials or dataset found.`);
