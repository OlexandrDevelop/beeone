import DataTable from "frappe-datatable";

// beeone: the one DataTable of the platform (query reports, report view, dialogs). frappe-datatable draws its body
// with HyperList: only the rows near the view are in the DOM and the rest is drawn after a scroll, so a fast scroll
// shows a white area first (user 2026-12-10). A report has all its rows on the client: draw them all at once, as one
// HTML string, and leave the scrolling to the browser. The library itself is not changed: only its body renderer
// (`renderRows`), the rest of it (view order, tree, sorting, filters, formatters, selection, total row) is its own.
const full_renderers = new WeakMap();
// rows put in at once with the table, more than a screen of the highest report window
const FIRST_ROWS = 100;
// the tone of a report cell (beeone_report_tones.wrap) on the cell itself: `.dt-cell.bo-tone-3`, not
// `.dt-cell:has(.bo-rt-3)`, which is matched against every cell of the thousands on each restyle
const TONE_WRAP = /class="bo-rt( [^"]*)"/;
const TONE = /^bo-rt-(\d|total|group|lead)$/;

function tone_classes(html) {
	const wrap = typeof html === "string" && html.includes("bo-rt") && TONE_WRAP.exec(html);
	if (!wrap) return "";
	return wrap[1]
		.split(" ")
		.filter((c) => TONE.test(c))
		.map((c) => "bo-tone-" + c.slice(6))
		.join(" ");
}

// the text of a cell for its label, as an attribute value: the tags out, the entities kept as they are
function text_of(html) {
	if (html === null || html === undefined) return "";
	return String(html)
		.replace(/<[^>]*>/g, "")
		.replace(/\s+/g, " ")
		.trim()
		.replace(/"/g, "&quot;");
}

function full_renderer_of(BodyRenderer) {
	if (full_renderers.has(BodyRenderer)) return full_renderers.get(BodyRenderer);
	class FullBodyRenderer extends BodyRenderer {
		renderRows(rows) {
			// a later render wins over the rest of an earlier one still waiting for its microtask
			const token = (this.fullRenderToken = (this.fullRenderToken || 0) + 1);
			this.visibleRows = rows;
			this.visibleRowIndices = rows.map((row) => row.meta.rowIndex);
			this.instance.noData = false;
			// what HyperList answered to the library: Style.setDimensions shrinks the body to the rows by it
			this.hyperlist = { _scrollHeight: rows.length * this.options.cellHeight };
			if (rows.length === 0) {
				this.bodyScrollable.innerHTML = this.getNoDataHTML();
				this.instance.noData = true;
				this.footer.innerHTML = "";
				return;
			}

			// a column the user cannot edit never opens the editor of its cells (CellManager.activateEditing): such a
			// cell goes without the empty editor box, a quarter of the elements of a report row
			const columns = this.datamanager.getColumns();
			// the rows in the view order of the library (sorting), only the visible ones (filters, closed tree nodes)
			const visible = new Set(this.visibleRowIndices);
			const html = [];
			for (const rowIndex of this.datamanager.rowViewOrder) {
				if (!visible.has(rowIndex)) continue;
				const row = this.datamanager.getRow(rowIndex);
				for (const cell of row) {
					if (columns[cell.colIndex]?.editable === false) cell.editable = false;
				}
				html.push(this.rowmanager.getRowHTML(row, row.meta));
			}
			// HyperList made the body the positioning box of its rows: keep it for what a cell places in it
			this.bodyScrollable.style.position = "relative";
			// The first screen goes in now; the rest in a microtask: still before the browser paints, but after the
			// code that sizes the table in this same task (column widths, header bands, the height of the body). Each
			// of its style writes followed by a read would otherwise restyle every row of a report of thousands.
			this.bodyScrollable.innerHTML = html.slice(0, FIRST_ROWS).join("");
			if (html.length > FIRST_ROWS) {
				queueMicrotask(() => {
					if (this.fullRenderToken !== token || !this.bodyScrollable.isConnected) return;
					this.bodyScrollable.insertAdjacentHTML("beforeend", html.slice(FIRST_ROWS).join(""));
					this.restoreState();
				});
			}
			this.restoreState();
			this.renderFooter();
		}
	}
	full_renderers.set(BodyRenderer, FullBodyRenderer);
	return FullBodyRenderer;
}

export default class BeeOneDataTable extends DataTable {
	initializeComponents() {
		super.initializeComponents();
		// the library does not export its BodyRenderer: take the class from the instance it has just made
		const FullBodyRenderer = full_renderer_of(this.bodyRenderer.constructor);
		this.bodyRenderer = new FullBodyRenderer(this);
		const cellmanager = this.cellmanager;
		// The content of a body cell as the library makes it, without its per cell parse of the HTML into a detached
		// element for a `title` (no_tooltips.js turns every title into `aria-label` afterwards): the label comes from
		// the HTML text. Header and filter cells and the tree column (its toggle and indent) stay with the library.
		const getCellContent = cellmanager.getCellContent.bind(cellmanager);
		cellmanager.getCellContent = (cell, refreshHtml = false) => {
			const { isHeader, isFilter, colIndex } = cell;
			const tree_column =
				this.options.treeView &&
				cell.indent !== undefined &&
				colIndex === this.datamanager.getColumnIndexById("_rowIndex") + 1;
			if (isHeader || isFilter || tree_column) return getCellContent(cell, refreshHtml);
			const format = cell.format || (cell.column && cell.column.format) || null;
			let html = cell.content;
			if (format) {
				html =
					!cell.html || refreshHtml
						? format(
								cell.content,
								this.datamanager.getRow(cell.rowIndex),
								cell.column,
								this.datamanager.getData(cell.rowIndex)
						  )
						: cell.html;
			}
			cell.html = html;
			const label = text_of(html);
			const edit =
				cell.editable !== false
					? `<div class="dt-cell__edit dt-cell__edit--col-${colIndex}"></div>`
					: "";
			return `<div class="dt-cell__content dt-cell__content--col-${colIndex}"${
				label ? ` aria-label="${label}"` : ""
			}>${html}</div>${edit}`;
		};
		const getCellHTML = cellmanager.getCellHTML.bind(cellmanager);
		cellmanager.getCellHTML = (cell) => {
			const html = getCellHTML(cell);
			const tone = tone_classes(cell.html);
			return tone ? html.replace('class="dt-cell ', `class="dt-cell ${tone} `) : html;
		};
	}
}

frappe.DataTable = BeeOneDataTable;
