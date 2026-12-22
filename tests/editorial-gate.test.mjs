import test from 'node:test';
import { execFileSync } from 'node:child_process';
test('the daily content gate fails closed, retains drafts and checks source evidence', () => {
  execFileSync('python3', ['-B', '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_editorial_gate.py'], { stdio: 'inherit' });
});
