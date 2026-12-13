const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { test } = require('node:test');

test('payments table saves its sorting state across reloads', () => {
  const template = fs.readFileSync(path.join(__dirname, '../templates/contracts/payments.html'), 'utf8');
  const script = template.match(/<script>\s*(\$\(document\)\.ready\([\s\S]*?)<\/script>/)[1];
  let options;
  const document = {};
  const $ = value => value === document
    ? { ready: fn => fn() }
    : { DataTable: config => { options = config; } };

  vm.runInNewContext(script, { $, document });

  assert.equal(options.stateSave, true);
  assert.equal(options.stateDuration, 0);
  assert.equal(options.columnDefs[0].orderable, false);
});