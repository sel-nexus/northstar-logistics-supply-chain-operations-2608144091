const { spawn } = require('node:child_process');
const path = require('node:path');

for (const key of ['E2E_DATABASE_URL', 'JWT_SECRET']) {
  if (!process.env[key]) throw new Error(`${key} must be set for the isolated E2E database`);
}
const child = spawn(process.env.E2E_PYTHON || 'python3', [path.join(__dirname, 'e2e-database.py')], {
  cwd: path.resolve(__dirname, '../../backend'),
  env: process.env,
  stdio: 'inherit',
});
child.on('error', error => { console.error(error); process.exitCode = 1; });
child.on('exit', (code, signal) => { process.exitCode = signal ? 1 : (code ?? 1); });
let stopping = false;
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => {
  if (!stopping) { stopping = true; child.kill(signal); }
});
