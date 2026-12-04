// Accounting flags come from the same cached settings used by server validation.
frappe.ui.form.on('Serial Number', {
    refresh(frm) {
        return refresh_serial_context(frm);
    },
    item(frm) {
        // Update context before the shared helper snapshots the document.
        // Otherwise its stale-response guard could discard the cleared links.
        return refresh_serial_context(frm, () => beeone_app.forms.triggerFieldChange(frm, 'item'));
    }
});

function refresh_serial_context(frm, onReady) {
    const item = frm.doc.item;
    return frappe.call({
        method: 'beeone_app.products.doctype.serial_number.serial_number_form.get_form_context',
        args: { item },
        callback(r) {
            if (frm.doc.item !== item) return;
            frm.doc.__onload = frm.doc.__onload || {};
            frm.doc.__onload.serial_context = r.message;
            frm.refresh_fields();
            if (onReady) onReady();
        }
    });
}
