// Isolated lifecycle tests with API fixtures; these do not verify live OAuth.
const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');

const source = readFileSync(path.join(__dirname, '../src/components/auth/AuthProvider.tsx'), 'utf8');
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.React, esModuleInterop: true },
}).outputText;

function initialize({ configured = true, syncFails = false, noSession = false } = {}) {
  const states = [];
  const effects = [];
  const calls = [];
  const user = { id: 'fixture-user', display_name: 'Test user', workspaces: [] };
  const react = {
    createContext: () => ({ Provider: () => null }),
    createElement: () => null,
    useContext: () => null,
    useCallback: (callback) => callback,
    useEffect: (effect) => effects.push(effect),
    useState: (value) => {
      const index = states.push(value) - 1;
      return [value, (next) => { states[index] = next; }];
    },
  };
  const api = {
    getSupabaseConfig: async () => ({ configured, supabase_url: 'https://example.invalid', supabase_anon_key: 'fixture' }),
    syncSupabaseSession: async () => {
      calls.push('sync');
      if (syncFails) throw new Error('Fixture sync rejection');
      return user;
    },
    getCurrentUser: async () => { calls.push('me'); return user; },
  };
  const exports = {};
  vm.runInNewContext(compiled, {
    exports,
    require: (name) => {
      if (name === 'react') return react;
      if (name === '../../lib/api-client') return { api };
      if (name === '../../lib/supabase') return {
        setSupabaseConfig: () => {},
        getSupabaseClient: () => configured ? { auth: {
          getSession: async () => ({ data: { session: noSession ? null : { access_token: 'fixture-token' } } }),
          onAuthStateChange: () => ({ data: { subscription: { unsubscribe() {} } } }),
        } } : null,
      };
      if (name === './SupabaseAuthModal') return { SupabaseAuthModal: () => null };
      throw new Error(`Unexpected dependency: ${name}`);
    },
  });
  exports.AuthProvider({ children: null });
  const cleanup = effects[0]();
  return { states, calls, user, cleanup };
}

for (const scenario of [
  { name: 'successful existing Supabase session', options: {}, calls: ['sync'] },
  { name: 'native ORION session', options: { configured: false }, calls: ['me'] },
  { name: 'Supabase without a browser session', options: { noSession: true }, calls: ['me'] },
  { name: 'failed sync falls back to ORION session', options: { syncFails: true }, calls: ['sync', 'me'] },
]) {
  test(`finishes loading after ${scenario.name}`, async () => {
    const app = initialize(scenario.options);
    await new Promise(setImmediate);
    assert.deepEqual(app.calls, scenario.calls);
    assert.equal(app.states[0], app.user);
    assert.equal(app.states[1], false, 'session initialization must leave the loading screen');
    app.cleanup();
  });
}
