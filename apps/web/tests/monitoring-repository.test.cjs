const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');

const source = readFileSync(path.join(__dirname, '../src/components/settings/pages/MonitoringSettings.tsx'), 'utf8');
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.React, esModuleInterop: true },
}).outputText;

// Mount a fresh component on each reload while retaining only the browser URL.
async function mount(browser, repos) {
  const hooks = [], reads = [];
  let cursor, effects, selector, poll, healthReads = 0;
  const scanReads = [];
  function memo(value, deps, effect = false) {
    const i = cursor++;
    if (!hooks[i] || deps.some((d, j) => hooks[i].deps[j] !== d)) {
      hooks[i]?.cleanup?.();
      hooks[i] = { value, deps };
      if (effect) effects.push(() => { hooks[i].cleanup = value(); });
    }
    return hooks[i].value;
  }
  const react = {
    createElement(type, props) {
      if (props?.ariaLabel === 'Repository for monitoring') selector = props;
      return null;
    },
    useEffect: (fn, deps) => memo(fn, deps, true),
    useCallback: memo,
    useRef: value => hooks[cursor++] ??= { current: value },
    useState(value) {
      const i = cursor++;
      if (!(i in hooks)) hooks[i] = value;
      return [hooks[i], next => { hooks[i] = next; }];
    },
  };
  const api = {
    listRepos: async () => repos,
    getMonitoringStatus: async () => { healthReads++; return null; },
    getRepoSecurityOverview: async id => { reads.push(id); return { monitoring_enabled: true }; },
    listRepoScans: async id => { scanReads.push(id); return []; },
  };
  const exports = {};
  vm.runInNewContext(compiled, {
    exports, URL, document: { hidden: false },
    window: {
      ...browser,
      setInterval(fn) { poll = fn; return 1; },
      clearInterval() { poll = null; },
    },
    require(name) {
      if (name === 'react') return react;
      if (name === 'next/navigation') return { useSearchParams: () => new URL(browser.location.href).searchParams };
      if (name.endsWith('/api-client')) return { api, ApiError: class ApiError extends Error {} };
      if (name.endsWith('/AuthProvider')) return { useAuth: () => ({ signOut: async () => {} }) };
      if (name === 'next/link' || name === 'lucide-react' || name.endsWith('/SettingsPrimitives')) return {};
      throw Error(name);
    },
  });
  for (let i = 0; i < 4; i++) {
    cursor = 0; effects = [];
    exports.MonitoringSettings({});
    effects.forEach(fn => fn());
    await new Promise(setImmediate);
  }
  return { selector, reads, scanReads, healthReads: () => healthReads, refresh: () => poll() };
}

test('refresh restores the explicitly selected monitoring repository and checks current access', async () => {
  const location = { href: 'http://localhost/settings?section=monitoring' };
  const browser = { location, history: { replaceState: (_state, _title, url) => { location.href = url.href; } } };
  const repos = [{ id: 'guess', full_name: 'owner/Guess' }, { id: 'orion', full_name: 'owner/ORION' }];
  const first = await mount(browser, repos);
  assert.equal(first.selector.value, '');
  assert.deepEqual(first.reads, []);
  first.selector.onChange('orion');
  assert.equal(new URL(location.href).searchParams.get('section'), 'monitoring');
  const refreshed = await mount(browser, repos);
  assert.equal(refreshed.selector.value, 'orion');
  assert.deepEqual(refreshed.reads, ['orion']);
  await refreshed.refresh();
  assert.equal(refreshed.healthReads(), 2);
  assert.deepEqual(refreshed.scanReads, ['orion', 'orion']);
  assert.deepEqual(refreshed.reads, ['orion']);
  const revoked = await mount(browser, [repos[0]]);
  assert.equal(revoked.selector.value, '');
  assert.deepEqual(revoked.reads, []);
});
