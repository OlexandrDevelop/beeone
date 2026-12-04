// Execute the shipped form callbacks and installed Frappe depends_on expressions.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { contexts, fields } = JSON.parse(process.argv[2]);
let handlers;
let context;
let change;
global.frappe = {
    ui: { form: { on: (doctype, callbacks) => {
        assert.equal(doctype, 'Serial Number');
        handlers = callbacks;
    } } },
    call: request => {
        assert.equal(request.args.item, 'ITEM');
        request.callback({ message: context });
    }
};
global.beeone_app = { forms: { triggerFieldChange: (_frm, field) => { change = field; } } };
vm.runInThisContext(fs.readFileSync(path.resolve(__dirname,
    '../../products/doctype/serial_number/serial_number.js'), 'utf8'));
const doc = { item: 'ITEM', __islocal: 1 };
let refreshes = 0;
const frm = { doc, refresh_fields: () => { refreshes++; } };
const evaluate = expression => Boolean(Function('doc', `return (${expression.slice(5)})`)(doc));
assert.equal(evaluate(fields.item.read_only_depends_on), false);
doc.__islocal = 0;
assert.equal(evaluate(fields.item.read_only_depends_on), true);
const expected = [
    { variantVisible: true, variantReadonly: false, variantRequired: true, batchVisible: true },
    { variantVisible: true, variantReadonly: true, variantRequired: false, batchVisible: false },
    { variantVisible: false, variantReadonly: false, variantRequired: true, batchVisible: false }
];
contexts.forEach((value, index) => {
    context = value;
    handlers.refresh(frm);
    assert.equal(evaluate(fields.item_variant.depends_on), expected[index].variantVisible);
    assert.equal(evaluate(fields.item_variant.read_only_depends_on), expected[index].variantReadonly);
    assert.equal(evaluate(fields.item_variant.mandatory_depends_on), expected[index].variantRequired);
    assert.equal(evaluate(fields.batch.depends_on), expected[index].batchVisible);
});
handlers.item(frm);
assert.equal(change, 'item');
assert.equal(refreshes, 4);
