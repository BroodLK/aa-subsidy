const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { test } = require('node:test');

const source = fs.readFileSync(path.join(__dirname, '../static/aasubsidy/js/review.js'), 'utf8');
const updateRow = source.slice(source.indexOf('    function updateContractRow('), source.indexOf('    async function refreshRowSummariesOnLoad('));

function render(analysis) {
  const display = { textContent: '', innerHTML: '' };
  const cell = { querySelector: () => display, setAttribute: () => {} };
  const context = {
    document: { querySelector: () => ({ cells: [cell] }) },
    getColumnIndex: name => name === 'doctrine' ? 0 : -1,
    window: { AASubsidyConfig: { closeMatchThreshold: 70 } },
    escapeHtml: text => text.replaceAll('&', '&amp;').replaceAll('<', '&lt;'),
  };
  vm.runInNewContext(`${updateRow}\nupdateContractRow('1', analysis);`, { ...context, analysis });
  return display.innerHTML;
}

test('forced doctrine displays normally even when matching needs review', () => {
  assert.equal(render({ selected_fit_id: 1, selected_fit_name: 'Fleet & Fit', match_source: 'forced', match_status: 'needs_review', warnings: [{ code: 'ambiguous_match' }] }), '<div>Fleet &amp; Fit</div>');
});

test('unforced doctrine still needs review', () => {
  assert.equal(render({ selected_fit_id: 1, selected_fit_name: 'Fleet Fit', match_source: 'auto', match_status: 'needs_review' }), '<div class="text-warning">Needs review: Fleet Fit</div>');
});