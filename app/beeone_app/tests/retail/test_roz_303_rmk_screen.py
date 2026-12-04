"""ROZ-303: approved POS screen/scanner/log contracts (T-2601)."""
import json
import subprocess
import uuid
from datetime import date, timedelta
from pathlib import Path

import frappe
from frappe.beeone.registers.posting import Moment

from beeone_app.company.settings import clear_settings_cache
from beeone_app.retail.fiscal.registry import reset_emulators
from beeone_app.retail.page.pos_workplace import pos_workplace as w
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories.company import make_user
from beeone_app.tests.factories.inventory import put_bin_stock, put_stock
from beeone_app.tests.factories.pricing import make_item_price
from beeone_app.tests.factories.products import (
    make_item,
    make_item_barcode,
    make_uom,
    make_vat_rate,
)
from beeone_app.tests.factories.retail import make_pos_register


class TestRoz303RmkScreen(HiveFirmTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        frappe.db.set_single_value("BeeOne Settings", {"use_retail": 1, "use_multi_currency": 1, "allow_negative_stock": 0})
        clear_settings_cache()
        reset_emulators()
        self.cashier = make_user(roles=["Касир"]).name
        self.register = make_pos_register(cashiers=[{"user": self.cashier, "can_close_shift": 1, "can_refund": 1}])
        no_vat = frappe.db.get_value("VAT Rate", {"rate": 0}, "name") or make_vat_rate(vat_kind="not_object", rate=0).name
        # the predefined «Без ПДВ» (docs/номенклатура/ставки-пдв.md) is the row rate of a receipt «Не оподатковується ПДВ»
        if not frappe.db.exists("VAT Rate", {"vat_kind": "exempt"}):
            make_vat_rate(vat_kind="exempt", rate=0)
        self.item = make_item(vat_rate=no_vat, stock_uom=make_uom(symbol="kg").name)
        make_item_price(price_type=self.register.price_type, item=self.item.name, uom=self.item.stock_uom, price=25)
        early = Moment(date(2026, 1, 1), timedelta(0), frappe.utils.now_datetime(), "pos303")
        put_stock(self.register.organization, self.register.warehouse, self.item.name, 50, amount=500, moment=early)
        put_bin_stock(self.register.organization, self.register.warehouse, self.item.name, 50, moment=early)
        frappe.set_user(self.cashier)

        self.session_id = str(uuid.uuid4())
        self.code = "SCAN303" + frappe.generate_hash(length=8)
        make_item_barcode(item=self.item.name, uom=self.item.stock_uom, barcode=self.code)
        w.open_shift(self.register.name)

    def tearDown(self):
        frappe.set_user("Administrator")
        super().tearDown()

    def scan(self, code=None, qty=1):
        return w.scan(self.register.name, code or self.code, qty, session_id=self.session_id)["receipt"]

    def events(self):
        return frappe.get_all("POS Event Log", filters={"session_id": self.session_id},
                              fields=["event", "data", "pos_register", "source"], ignore_permissions=True)

    def test_scan_barcode_adds_line(self):
        receipt = self.scan()
        self.assertEqual(receipt["total"], 25)
        self.assertEqual(len(receipt["rows"]), 1)
        row = receipt["rows"][0]
        exempt = frappe.db.get_value("VAT Rate", {"vat_kind": "exempt"}, "name")
        self.assertTrue(exempt)
        self.assertEqual((row["item"], row["qty"], row["price"], row["vat_rate"]), (self.item.name, 1, 25, exempt))
        self.assertEqual(frappe.db.get_value("POS Receipt", receipt["name"], "docstatus"), 0)
        self.assertEqual(frappe.db.db_type, "postgres")

    def test_scan_same_item_increments(self):
        first = self.scan()
        second = self.scan()
        self.assertEqual(first["name"], second["name"])
        self.assertEqual((len(second["rows"]), second["rows"][0]["qty"], second["total"]), (1, 2, 50))

    def test_scan_qty_prefix(self):
        self.assertEqual(self.scan(qty=3)["rows"][0]["qty"], 3)
        self.run_js(r'''
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(page + '/pos_workplace.js', 'utf8');
const start = src.indexOf('\tfunction scan(text,');
const end = src.indexOf('\n\tfunction choose(', start);
let next_qty = null, busy = false, state = {pos_register:'R'}, selected, calls=[], renders=0;
const logger = {emit(){}}, render=()=>renders++, focus_scan=()=>{}, choose=()=>{};
const api=(name,args)=>{calls.push(args);return Promise.resolve({receipt:{}})};
eval(src.slice(start,end));
scan('*3'); scan('ABC');
if (calls.length !== 1 || calls[0].qty !== 3 || renders !== 1) throw Error('quantity prefix');
''')

    def test_scan_not_found_message(self):
        with self.assertRaisesRegex(frappe.ValidationError, "Штрихкод UNKNOWN303 не знайдено"):
            self.scan("UNKNOWN303")
        self.assertIsNone(w.get_state(self.register.name)["receipt"])

    def test_scan_no_price_message(self):
        frappe.db.delete("Item Price", {"item": self.item.name})
        with self.assertRaisesRegex(frappe.ValidationError, "Для „.*“ не задано ціну"):
            self.scan()
        self.assertIsNone(w.get_state(self.register.name)["receipt"])

    def test_weighted_barcode(self):
        make_item_barcode(item=self.item.name, uom=self.item.stock_uom, barcode="2012345")
        receipt = self.scan("2012345012349")
        self.assertEqual(receipt["rows"][0]["qty"], 1.234)
        with self.assertRaisesRegex(frappe.ValidationError, "Штрихкод 2012345012345 не знайдено"):
            self.scan("2012345012345")
        self.assertEqual(w.get_state(self.register.name)["receipt"]["rows"][0]["qty"], 1.234)
        self.assertIn("scan.weighted", {e.event for e in self.events()})

    def test_search_by_name_and_sku(self):
        frappe.db.set_value("Item", self.item.name, "sku", "SKU303" + self.item.name)
        for text in (self.item.item_name, "SKU303" + self.item.name):
            choices = w.search(text, self.register.name)
            self.assertIn(self.item.name, {r["item"] for r in choices})
            row = next(r for r in choices if r["item"] == self.item.name)
            self.assertEqual((row["price"], row["stock"]), (25, 50))
        from beeone_app.tests.factories.products import make_item
        empty = make_item(item_name="ZERO303" + frappe.generate_hash(length=8))
        self.assertEqual(w.search(empty.item_name, self.register.name), [])

    def test_scan_writes_events(self):
        from beeone_app.retail.pos_log import write
        write([{"session_id": self.session_id, "seq": 1, "event": "scan.input", "source": "page",
                "pos_register": self.register.name, "data": {"code": self.code}}])
        self.scan()
        with self.assertRaises(frappe.ValidationError):
            self.scan("UNKNOWN303")
        self.assertTrue({"scan.input", "scan.found", "scan.not_found", "cart.add"} <= {e.event for e in self.events()})
        self.assertTrue(all(e.pos_register == self.register.name for e in self.events()))

    def test_cart_qty_remove_events(self):
        receipt = self.scan()
        receipt = w.set_qty(receipt["name"], 1, 3, self.session_id)["receipt"]
        self.assertEqual(receipt["total"], 75)
        receipt = w.remove_row(receipt["name"], 1, self.session_id)["receipt"]
        self.assertEqual((receipt["rows"], receipt["total"]), ([], 0))
        events = {e.event: frappe.parse_json(e.data) for e in self.events()}
        self.assertEqual((events["cart.qty"]["old_qty"], events["cart.qty"]["qty"]), (1, 3))
        self.assertEqual(events["cart.remove"]["old_qty"], 3)

    def run_js(self, script):
        page = Path(w.__file__).parent
        result = subprocess.run(["node", "-e", "const page=" + json.dumps(str(page)) + ";\n" + script],
                                check=False, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_page_assets(self):
        page = frappe.get_doc("Page", "pos-workplace")
        page.load_assets()
        self.assertIn("beeone_app.POSLogClient = class", page.script)
        self.assertIn(".hf-pos-screen", page.style)
        self.assertIn("min-height: 48px", page.style)
        self.assertNotIn("{% include", page.script)

    def test_client_log_batches_offline_masking_and_errors(self):
        self.run_js(r'''
const fs=require('fs'), vm=require('vm'), assert=require('assert');
const handlers={}, intervals=[], storage={};
const target={addEventListener:(k,fn)=>handlers[k]=fn,removeEventListener:()=>{}};
const localStorage={setItem:(k,v)=>{storage[k]=v;localStorage[k]=v},getItem:k=>storage[k],removeItem:k=>{delete storage[k];delete localStorage[k]}};
let sent=[];
const ctx={frappe:{provide:()=>{},call:async r=>{sent.push(r.args.events);return {message:{written:r.args.events.length}}}},
 beeone_app:{},crypto:{randomUUID:()=> '12345678-1234-1234-1234-123456789012'},localStorage,
 window:target, document:{...target, visibilityState:'hidden'},navigator:{onLine:false,userAgent:'test'},screen:{width:1024,height:768},
 setInterval:fn=>{intervals.push(fn);return intervals.length},clearInterval:()=>{}, Date, console};
vm.runInNewContext(fs.readFileSync(page+'/pos_log_client.js','utf8'),ctx);
(async()=>{
 const log=new ctx.beeone_app.POSLogClient(()=>({pos_register:'R'}));
 for(let i=0;i<5100;i++) log.emit('scan.input',{code:'ABC',password:'hidden',nested:{pin:'1234'}});
 await Promise.resolve();
 assert.equal(log.queue.length,5000);assert(log.queue.some(e=>e.event==='log.dropped'));
 assert.equal(JSON.parse(storage[log.key]).length,5000);
 assert(!JSON.stringify(storage).includes('hidden'));assert(!JSON.stringify(storage).includes('1234"'));
 const seqs=log.queue.map(e=>e.seq);assert(seqs.every((n,i)=>!i||n>seqs[i-1]));
 ctx.navigator.onLine=true; await log.flush();assert.equal(sent[0].length,50);
 assert.equal(log.queue.length,4950);
 handlers.error({message:'broken',error:{stack:'stack'}});
 await new Promise(resolve=>setImmediate(resolve));
 assert.equal(sent.at(-1)[0].event,'session.error');
 handlers.unhandledrejection({reason:'rejected'});await new Promise(resolve=>setImmediate(resolve));
 assert.equal(sent.at(-1)[0].level,'error');
 assert.equal(log.queue.length,4950);
 const successful=ctx.frappe.call;
 ctx.frappe.call=async()=>{throw Error('offline')};
 await log.flush();assert.equal(log.queue.length,4950);
 ctx.frappe.call=successful;
 await log.flush();assert.equal(log.queue.length,4900);
 localStorage.setItem('hf.pos.log.closed',JSON.stringify([{event:'session.close',seq:1,session_id:'old'}]));
 await log.replay();assert.equal(sent.at(-1)[0].session_id,'old');
 assert.equal(localStorage.getItem('hf.pos.log.closed'),undefined);
 log.close();
})().catch(e=>{console.error(e);process.exitCode=1});
''')

    def test_global_scanner_enter_pause_and_dialog_queue(self):
        self.run_js(r'''
const fs=require('fs'), assert=require('assert');
const src=fs.readFileSync(page+'/pos_workplace.js','utf8');
const a=src.indexOf('    const scans = []'),b=src.indexOf('\t// ------------------------------------------------------------ keys and scanner',a);
let now=1000, handler, timeout, interval, dialog_open=false,busy=false;
const state={shift:'S'},root={find:()=>({val(){}})},frappe={get_route_str:()=> 'pos-workplace'};
const $=()=>({length:0}), performance={now:()=>now}, calls=[];
const scan=(...v)=>calls.push(v),setTimeout=fn=>{timeout=fn},clearTimeout=()=>{},setInterval=fn=>{interval=fn};
const document={addEventListener:(name,fn)=>{handler=fn}};
eval(src.slice(a,b));
const key=(k,target)=>{handler({key:k,target,preventDefault(){},stopImmediatePropagation(){}});now+=10};
'ABC'.split('').forEach(k=>key(k));key('Enter');assert.equal(calls[0][0],'ABC');
'XYZ'.split('').forEach(k=>key(k));timeout();assert.equal(calls[1][0],'XYZ');
dialog_open=true;const field={value:'100'};key('D',field);field.value+='D';key('E',field);key('F',field);key('Enter',field);assert.equal(calls.length,2);assert.equal(field.value,'100');
dialog_open=false;interval();assert.equal(calls[2][0],'DEF');
now+=200;key('a');now+=100;key('b');timeout();assert.equal(calls.length,3);
''')
