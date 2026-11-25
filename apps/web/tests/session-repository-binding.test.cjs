// Component interaction regressions with API fixtures, not browser end-to-end evidence.
const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');

const source = readFileSync(path.join(__dirname, '../src/app/page.tsx'), 'utf8');
const compiled = ts.transpileModule(source + '\nexport { OrionHomeContent as TestHome };', {
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.React, esModuleInterop: true },
}).outputText;

function mount(sessionId = null) {
  const hooks = [], pendingEffects = [], listeners = new Map(), calls = [];
  let cursor = 0, query = sessionId, tree, confirm = true, preferences = null;
  const repos = [
    { id: 'repo-a', workspace_id: 'workspace-a', full_name: 'owner/a' },
    { id: 'repo-b', workspace_id: 'workspace-b', full_name: 'owner/b' },
  ];
  const sessions = { existing: { id: 'existing', repo_id: 'repo-b', workspace_id: 'workspace-b', title: 'Existing B', model: 'fixture', pinned_commit_sha: 'b'.repeat(40) } };
  const react = {
    createElement: (type, props, ...children) => ({ type, props: { ...props, children } }),
    Suspense: 'Suspense',
    useState: (initial) => {
      const i = cursor++;
      if (!hooks[i]) hooks[i] = { value: initial };
      return [hooks[i].value, (value) => { hooks[i].value = typeof value === 'function' ? value(hooks[i].value) : value; }];
    },
    useRef: (initial) => {
      const i = cursor++;
      if (!hooks[i]) hooks[i] = { current: initial };
      return hooks[i];
    },
    useEffect: (effect, deps) => {
      const i = cursor++;
      if (!hooks[i] || deps.some((dep, j) => dep !== hooks[i].deps[j])) {
        hooks[i]?.cleanup?.();
        hooks[i] = { deps };
        pendingEffects.push(() => { hooks[i].cleanup = effect(); });
      }
    },
  };
  const api = {
    listRepos: async () => repos,
    listProviders: async () => [],
    getSession: async (id) => sessions[id],
    listMessages: async () => [],
    createSession: async (data) => { calls.push({ operation: 'create', data }); return { id: 'new-session', ...data, pinned_commit_sha: 'a'.repeat(40) }; },
    postMessage: async (id, content) => { calls.push({ operation: 'post', id, content }); },
  };
  const exports = {};
  vm.runInNewContext(compiled, {
    exports, console,
    window: {
      confirm: () => confirm,
      history: { pushState: (_state, _title, url) => { query = new URL(url, 'http://localhost').searchParams.get('session'); } },
      addEventListener: (name, fn) => listeners.set(name, fn),
      removeEventListener: (name) => listeners.delete(name),
      dispatchEvent: (event) => listeners.get(event.type)?.(event),
    },
    document: { addEventListener() {}, removeEventListener() {} },
    CustomEvent: class { constructor(type, opts) { this.type = type; this.detail = opts?.detail; } },
    requestAnimationFrame: (fn) => { fn(); return 1; }, cancelAnimationFrame() {},
    require: (name) => {
      if (name === '../components/theme/ThemeProvider') return { useSettingsTheme: () => ({ preferences }) };
      if (name === 'react') return react;
      if (name === 'next/navigation') return { useSearchParams: () => new URLSearchParams(query ? `session=${query}` : '') };
      if (name === '../lib/api-client') return { api };
      if (name === 'lucide-react') return new Proxy({}, { get: (_target, key) => key });
      if (name === 'next/image') return 'Image';
      if (name.includes('workspace-view')) return { WorkspaceView: 'WorkspaceView' };
      if (name.includes('MarkdownView')) return { MarkdownView: 'MarkdownView' };
      throw new Error(`Unexpected dependency ${name}`);
    },
  });
  function render() { cursor = 0; tree = exports.TestHome(); pendingEffects.splice(0).forEach((fn) => fn()); }
  function find(predicate, node = tree) {
    if (!node || typeof node !== 'object') return null;
    if (Array.isArray(node)) { for (const child of node) { const result = find(predicate, child); if (result) return result; } return null; }
    return predicate(node) ? node : find(predicate, node.props?.children);
  }
  async function settle() { for (let i = 0; i < 3; i++) { await new Promise(setImmediate); render(); } }
  render();
  return {
    calls, api, sessions, settle, render,
    loadDefaults: (repoId) => {
      preferences = { general: { default_repo_id: repoId, default_mode: 'chat' }, personalization: {} };
      render();
    },
    selector: () => find((node) => node.type === 'select' && node.props['aria-label'] === 'Active repository'),
    setConfirm: (value) => { confirm = value; },
    navigate: (id) => { query = id; render(); },
    async send(text) {
      find((node) => node.type === 'textarea').props.onChange({ target: { value: text } });
      render();
      find((node) => node.type === 'textarea').props.onKeyDown({ key: 'Enter', shiftKey: false, preventDefault() {} });
      await settle();
    },
  };
}

test('loading an existing conversation makes its repository authoritative for follow-ups', async () => {
  const app = mount('existing');
  await app.settle();
  assert.equal(app.selector().props.value, 'repo-b');
  await app.send('Inspect another file');
  assert.equal(app.calls[0].operation, 'post');
  assert.equal(app.calls[0].id, 'existing');
});

test('repository switching requires confirmation and starts a session in the repository workspace', async () => {
  const app = mount('existing');
  await app.settle();
  app.setConfirm(false);
  app.selector().props.onChange({ target: { value: 'repo-a' } });
  app.render();
  assert.equal(app.selector().props.value, 'repo-b');
  app.setConfirm(true);
  app.selector().props.onChange({ target: { value: 'repo-a' } });
  await app.settle();
  await app.send('Read source');
  assert.equal(app.calls[0].operation, 'create');
  assert.equal(app.calls[0].data.repo_id, 'repo-a');
  assert.equal(app.calls[0].data.workspace_id, 'workspace-a');
  assert.equal(app.sessions.existing.repo_id, 'repo-b');
});

test('a new session sends the selected repository workspace instead of a default workspace', async () => {
  const app = mount();
  await app.settle();
  app.selector().props.onChange({ target: { value: 'repo-b' } });
  app.loadDefaults('repo-a');
  await app.settle();
  await app.send('Explain source');
  assert.equal(app.calls[0].data.repo_id, 'repo-b');
  assert.equal(app.calls[0].data.workspace_id, 'workspace-b');
});
