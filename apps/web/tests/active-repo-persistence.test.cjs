const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');

const source = readFileSync(path.join(__dirname, '../src/lib/active-repo.ts'), 'utf8');
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, esModuleInterop: true },
}).outputText;

function loadActiveRepoHelper() {
  const storage = new Map();
  const events = [];
  const exports = {};
  vm.runInNewContext(compiled, {
    exports,
    CustomEvent: class {
      constructor(type, opts) {
        this.type = type;
        this.detail = opts?.detail;
      }
    },
    window: {
      localStorage: {
        getItem: (k) => (storage.has(k) ? storage.get(k) : null),
        setItem: (k, v) => storage.set(k, String(v)),
        removeItem: (k) => storage.delete(k),
      },
      dispatchEvent: (evt) => events.push(evt),
    },
  });
  return { ...exports, storage, events };
}

test('active repository persists across simulated route remounts and validates current access', () => {
  const helper = loadActiveRepoHelper();
  const repos = [{ id: 'orion' }, { id: 'cyclonet' }];

  assert.equal(helper.getStoredActiveRepoId(), null);
  helper.setStoredActiveRepoId('cyclonet');
  assert.equal(helper.getStoredActiveRepoId(), 'cyclonet');
  assert.equal(helper.events.length, 1);
  assert.equal(helper.events[0].type, helper.ACTIVE_REPO_EVENT);
  assert.equal(helper.events[0].detail.repoId, 'cyclonet');

  // Later dropdown mount validates stored selection ahead of first repo fallback.
  assert.equal(
    helper.pickPreferredRepoId(repos, null, helper.getStoredActiveRepoId()),
    'cyclonet',
  );

  // Explicit URL query overrides stored selection when present, otherwise stored wins.
  assert.equal(
    helper.pickPreferredRepoId(repos, 'orion', helper.getStoredActiveRepoId()),
    'orion',
  );

  // If the stored repo is no longer accessible, fall back to the first authorized repo.
  assert.equal(
    helper.pickPreferredRepoId([{ id: 'orion' }], null, helper.getStoredActiveRepoId()),
    'orion',
  );
});
