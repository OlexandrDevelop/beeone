import DataTable from "frappe-datatable";

// beeone: the one DataTable of the platform (query reports, report view, dialogs). frappe-datatable draws its body
// with HyperList: only the rows near the view are in the DOM and the rest is drawn after a scroll, so a fast scroll
// shows a white area first (user 2026-12-10). A report has all its rows on the client: draw them all at once, as one
// HTML string, and leave the scrolling to the browser. The library itself is not changed: only its body renderer
// (`renderRows`), the rest of it (view order, tree, sorting, filters, formatters, selection, total row) is its own.
const full_renderers = new WeakMap();
// rows put in at once with the table, more than a screen of the highest report window
const FIRST_ROWS = 100;
// a report of this many rows or more asks before it is drawn (query_report.js): all its rows go into the page
export const BIG_REPORT_ROWS = 20000;
// the wrapper a number formatter puts around its text (frappe.form.formatters._right); the column aligns it already
const RIGHT_WRAP = /^<div style=(["'])text-align: right\1>([\s\S]*)<\/div>$/;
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

function full_renderer_of(BodyRenderer) {
	if (full_renderers.has(BodyRenderer)) return full_renderers.get(BodyRenderer);
	class FullBodyRenderer extends BodyRenderer {
		renderRows(rows) {
			// a later render wins over the rest of an earlier one still waiting for its microtask
			const token = (this.fullRenderToken = (this.fullRenderToken || 0) + 1);
			this.visibleRows = rows;
			this.visibleRowIndices = rows.map((row) => row.meta.rowIndex);
			this.instance.noData = false;
			// What HyperList answered to the library: Style.setBodyStyle shrinks the body to the height of the rows by
			// it. A row is as high as its highest cell, so it is the height the rows take, not rows × cellHeight
			// (that clipped the last rows of a report with rows of several lines). A body of more than the first
			// rows is higher than any window: no layout is read for it.
			const body = this.bodyScrollable;
			const many = rows.length > FIRST_ROWS;
			this.hyperlist = {
				get _scrollHeight() {
					const last = body.lastElementChild;
					return many || !last ? Infinity : last.offsetTop + last.offsetHeight;
				},
			};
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
				html.push(this.instance.bodyRowHTML(row, row.meta));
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

// the data attributes of a row or a cell, as the library writes them (utils.makeDataAttributeString)
function data_attributes(props) {
	let out = "";
	for (const key in props) {
		if (props[key] === undefined) continue;
		out += ` data-${key.replace(/([A-Z])/g, (g) => "-" + g.toLowerCase())}="${props[key]}"`;
	}
	return out;
}

export default class BeeOneDataTable extends DataTable {
	initializeComponents() {
		super.initializeComponents();
		// the library does not export its BodyRenderer: take the class from the instance it has just made
		const FullBodyRenderer = full_renderer_of(this.bodyRenderer.constructor);
		this.bodyRenderer = new FullBodyRenderer(this);
		// A row is as high as its highest cell (a long name on several lines, the parts of a resource one under
		// another): `cellHeight` is the least height of a cell, not its height. The cells of a row stretch to the
		// row (.dt-row is a flex row), so the borders and the tone of every cell go down to the next row.
		this.style.setCellHeight = function () {
			this.setStyle(".dt-cell", { minHeight: this.options.cellHeight + "px" });
		};
		const cellmanager = this.cellmanager;
		// The content of a body cell as the library makes it, without its per cell parse of the HTML into a detached
		// element for a `title` (no_tooltips.js turns every title into `aria-label` afterwards): the text of the cell
		// is its accessible name already, and an `aria-label` on an element with no role is not read (T-2781: one
		// attribute less on each of the thousands of cells). Header and filter cells and the tree column (its toggle
		// and indent) stay with the library.
		const getCellContent = cellmanager.getCellContent.bind(cellmanager);
		cellmanager.getCellContent = (cell, refreshHtml = false) => {
			const { isHeader, isFilter, colIndex } = cell;
			const tree_column =
				this.options.treeView &&
				cell.indent !== undefined &&
				colIndex === this.datamanager.getColumnIndexById("_rowIndex") + 1;
			if (isHeader || isFilter || tree_column) return getCellContent(cell, refreshHtml);
			const column = cell.column || this.datamanager.getColumn(colIndex) || {};
			const format = cell.format || column.format || null;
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
			// a number of a column aligned to the right goes without its own <div style="text-align: right">: one
			// element and one inline style less in each number cell of a report
			if (column.align === "right" && typeof html === "string" && html.startsWith("<div style=")) {
				const wrap = RIGHT_WRAP.exec(html);
				if (wrap && !wrap[2].includes("<div")) html = wrap[2];
			}
			cell.html = html;
			const edit =
				cell.editable !== false
					? `<div class="dt-cell__edit dt-cell__edit--col-${colIndex}"></div>`
					: "";
			return `<div class="dt-cell__content dt-cell__content--col-${colIndex}">${html}</div>${edit}`;
		};
		const getCellHTML = cellmanager.getCellHTML.bind(cellmanager);
		cellmanager.getCellHTML = (cell) => {
			const html = getCellHTML(cell);
			const tone = tone_classes(cell.html);
			return tone ? html.replace('class="dt-cell ', `class="dt-cell ${tone} `) : html;
		};
	}

	// A body row as the library draws it (RowManager.getRowHTML, CellManager.getCellHTML), in one line: the
	// indents of the library templates were text nodes, more than half of the nodes of a report. The sticky columns
	// are found once per row, not once per cell.
	bodyRowHTML(row, props) {
		const columns = this.datamanager.getColumns();
		let last_sticky = -1;
		for (const column of columns) if (column.sticky) last_sticky = column.colIndex;
		const closed = props.isTreeNodeClose ? " dt-cell--tree-close" : "";
		let cells = "";
		for (const cell of row) {
			const { rowIndex, colIndex } = cell;
			const column = cell.column || columns[colIndex] || {};
			const content = this.cellmanager.getCellContent(cell);
			const tone = tone_classes(cell.html);
			let cls = `dt-cell dt-cell--col-${colIndex} dt-cell--${colIndex}-${rowIndex} dt-cell--row-${rowIndex}${closed}`;
			if (column.sticky) cls += " dt-cell--sticky";
			if (colIndex === last_sticky) cls += " dt-cell--sticky-last";
			if (tone) cls += " " + tone;
			cells += `<div class="${cls}" data-row-index="${rowIndex}" data-col-index="${colIndex}" tabindex="0">${content}</div>`;
		}
		return `<div class="dt-row dt-row-${props.rowIndex}"${data_attributes(props)}>${cells}</div>`;
	}
}

frappe.DataTable = BeeOneDataTable;
