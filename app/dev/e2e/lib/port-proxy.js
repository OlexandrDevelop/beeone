// TCP forwarder 127.0.0.1:<from> → 127.0.0.1:<to> in the network of the frappe container of a pool stack.
// The site_config host_name of a pool stack is http://localhost:<WEB_PORT> (the port mapped on the host); the server
// uses it for its own requests (wkhtmltopdf of the PDF print). Inside the container that port is free: run.sh starts this
// forwarder there, so the browser and the server use the same address, as on a real site.
const net = require("net");
const [from, to] = process.argv.slice(2).map(Number);
net.createServer((client) => {
	const server = net.connect(to, "127.0.0.1");
	client.pipe(server).pipe(client);
	client.on("error", () => server.destroy());
	server.on("error", () => client.destroy());
}).listen(from, "127.0.0.1");
