// Contract tests for settings changes, persisted verification, and safe refusal.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(require('node:path').join(__dirname, 'agent_settings.js'), 'utf8');

function fixture({missing = false, persist = true, path = '/project/test', markup = 'role', joinedLabels = false} = {}) {
  let opened = false, menu = null, saves = 0, clicks = [];
  function element(label, onClick = () => {}, attrs = {}) {
    return {
      innerText: label, get textContent() { return this.innerText; }, parentElement: null,
      getAttribute: key => attrs[key] ?? null,
      getBoundingClientRect: () => ({width: 100, height: 30}),
      querySelectorAll: () => [], closest: () => null,
      click() {clicks.push(label); onClick();}
    };
  }
  const groups = [
    ['Confirm before generating', ['Always', 'Never']],
    ['Image generation default aspect ratio', ['1:1', '16:9']],
    ['Image generation default output count', ['x2', 'x1']],
    ['Video generation default aspect ratio', ['9:16', '16:9']],
    ['Video generation default output count', ['x4', 'x1']]
  ].map(([label, values]) => {
    const g = element('', undefined, {'aria-label': label});
    g.tagName = 'DIV';
    if (markup === 'fieldset') {
      g.tagName = 'FIELDSET';
      g.getAttribute = () => null;
      const legend = element(label); legend.tagName = 'LEGEND'; g.children = [legend];
    }
    g.options = values.map((value, index) => {
      const optionLabel = joinedLabels && label === 'Confirm before generating' ? value + 'Agent will generate media.' : value;
      const e = element(value, () => g.options.forEach(r => r.checked = r === e), {'aria-label': optionLabel});
      e.checked = index === 0; return e;
    });
    g.querySelectorAll = selector => selector === 'input[type="radio"]' ? g.options : [];
    return g;
  });
  const models = ['Image generation default model', 'Video generation default model'].map(label =>
    element('Old model', () => {menu = label;}, {'aria-label': label}));
  const choices = ['🍌 Nano Banana 2.1', 'Omni 1.1 FlashLeaving 5 Dec', 'Omni 1.2 Flash'].map(value => element(value, () => {
    models.find(e => e.getAttribute('aria-label') === menu).innerText = value; menu = null;
  }));
  const save = element('Save', () => {saves++; opened = false; if (!persist) models[1].innerText = 'Old model';});
  const back = element('Back', () => {opened = false;});
  const panel = element('panel');
  const heading = element('Agent settings'); heading.parentElement = panel;
  const settings = element('Settings', () => {opened = true;});
  const instructions = element('Agent instructions');
  const composer = element('composer'); instructions.parentElement = composer;
  composer.querySelectorAll = () => [instructions, settings];
  const dangerous = element('Start generation', () => {throw Error('Must never generate');});
  panel.querySelectorAll = selector => {
    if (selector.startsWith('button')) return [...models, save, back];
    if (markup === 'fieldset' && !selector.includes('fieldset')) return [];
    if (markup === 'labelled' && !selector.includes('[aria-label]')) return [];
    return missing ? groups.slice(1) : groups;
  };
  const document = {
    body: element('body'), getElementById: () => null,
    querySelectorAll(selector) {
      if (selector.startsWith('h1')) return opened ? [heading] : [];
      if (selector.startsWith('[role="option"]')) return menu ? choices : [];
      return [instructions, settings, dangerous, ...(opened ? [...models, save] : [])];
    }
  };
  const context = vm.createContext({document, location: {pathname: path},
    getComputedStyle: () => ({display: 'block', visibility: 'visible'}), setTimeout: fn => {fn();}});
  vm.runInContext(source, context);
  return {run: options => context.flowBatchApplySettings(options), clicks, get saves() {return saves;}};
}

test('applies all seven settings, saves, reopens, and verifies without generating', async () => {
  const f = fixture(); const result = await f.run();
  assert.equal(result.ok, true); assert.equal(result.settingsVerified, true);
  assert.equal(f.saves, 1); assert.equal(result.changed.length, 7);
  assert.equal(f.clicks.filter(n => n === 'Settings').length, 2);
  assert.ok(!f.clicks.includes('Start generation'));
});
test('selects and verifies the requested video model', async () => {
  const f = fixture();
  const result = await f.run({videoModel:' omni  1.2 Flash '});
  assert.equal(result.settingsVerified,true);
  assert.ok(f.clicks.includes('Omni 1.2 Flash'));
  assert.ok(!f.clicks.includes('Omni 1.1 Flash'));
});
test('a partial model name does not match another model', async () => {
  const f = fixture();
  const result = await f.run({videoModel:'Omni 1.2'});
  assert.equal(result.settingsVerified,false);
  assert.equal(f.saves,0);
});
test('missing required control refuses before any settings edits or save', async () => {
  const f = fixture({missing: true}); const result = await f.run();
  assert.equal(result.ok, false); assert.equal(f.saves, 0);
  assert.deepEqual(f.clicks, ['Settings']);
});
test('failed persistence is never reported as verified', async () => {
  const f = fixture({persist: false}); const result = await f.run();
  assert.equal(result.ok, false); assert.equal(result.saved, true);
  assert.equal(result.settingsVerified, false);
});
test('outside a project refuses without clicks', async () => {
  const f = fixture({path: '/'}); const result = await f.run();
  assert.equal(result.ok, false); assert.equal(f.clicks.length, 0);
});
for (const markup of ['fieldset', 'labelled']) {
  test(`finds named ${markup} groups without explicit ARIA roles`, async () => {
    const f = fixture({markup}); const result = await f.run();
    assert.equal(result.ok, true); assert.equal(result.settingsVerified, true);
    assert.equal(f.saves, 1);
  });
}
test('handles Flow confirmation title and description without intervening whitespace', async () => {
  const f = fixture({markup: 'labelled', joinedLabels: true});
  assert.equal((await f.run()).settingsVerified, true);
});
test('desktop sequence saves, rechecks, then returns to the composer', async () => {
  const f = fixture({markup:'labelled', joinedLabels:true});
  const result = await f.run({returnToComposer:true});
  assert.equal(result.saved,true);assert.equal(result.settingsVerified,true);
  assert.equal(result.composerReady,true);assert.equal(f.clicks.at(-1),'Back');
});
