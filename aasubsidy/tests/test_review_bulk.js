const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { test } = require('node:test');

const source = fs.readFileSync(path.join(__dirname, '../static/aasubsidy/js/review.js'), 'utf8');
const bulk = source.slice(source.indexOf('    // ===== Bulk actions'), source.indexOf('    hideLoading();', source.indexOf('    // ===== Bulk actions')));

test('both bulk toolbars share selection and submit the same actions', async () => {
  const buttonHandler = new Map();
  const makeButtons = () => Array.from({ length: 2 }, () => {
    const b = {};
    b.addEventListener = (_, fn) => buttonHandler.set(b, fn);
    return b;
  });
  const buttons = { approve: makeButtons(), comment: makeButtons(), deny: makeButtons() };
  const counts = [{}, {}];
  const checkAll = { addEventListener: (_, fn) => { checkAll.change = fn; } };
  const rows = [
    { checked: false, closest: () => ({ style: {} }), getAttribute: () => '1' },
    { checked: true, closest: () => ({ style: { display: 'none' } }), getAttribute: () => '2' },
  ];
  const requests = [];
  const document = {
    getElementById: () => checkAll,
    querySelectorAll: selector => ({ '.bulk-selected-count': counts, '.bulk-approve': buttons.approve, '.bulk-approve-with-comment': buttons.comment, '.bulk-deny': buttons.deny, '.bulk-row-check': rows })[selector],
    querySelector: () => null,
    addEventListener: () => {},
  };
  vm.runInNewContext(bulk, {
    document, URLSearchParams, getSubsidySubmitValue: () => '100', showLoading: () => {},
    window: { AASubsidyConfig: { approveUrl: '/approve/0/', denyUrl: '/deny/0/', lang: {} }, prompt: () => 'reason' },
    fetch: async (url, options) => { requests.push([url, options.body.toString()]); },
    location: { reload: () => {} }, alert: () => {},
  });
  checkAll.checked = true;
  checkAll.change();
  assert.deepEqual(counts.map(count => count.textContent), ['1', '1']);
  const event = { preventDefault() {}, stopPropagation() {} };
  for (const group of Object.values(buttons)) {
    for (const b of group) await buttonHandler.get(b)(event);
  }
  assert.deepEqual(requests.map(([url]) => url), ['/approve/1/', '/approve/1/', '/approve/1/', '/approve/1/', '/deny/1/', '/deny/1/']);
  assert.match(requests[2][1], /comment=reason/);
  assert.match(requests[4][1], /comment=reason/);
});