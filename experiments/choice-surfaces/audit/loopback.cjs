// Keep the browser on a local trustworthy origin and relay its exact bytes to one product.
const net = require("node:net");
const [host, rawPort] = process.argv.slice(2);
const port = Number(rawPort);
if (!net.isIP(host) || !Number.isInteger(port) || port < 1 || port > 65535) {
  throw new Error("Expected one container IP and port");
}
const server = net.createServer({ allowHalfOpen: true }, (client) => {
  const product = net.connect({ host, port, allowHalfOpen: true });
  client.on("error", () => product.destroy());
  product.on("error", () => client.destroy());
  client.pipe(product).pipe(client);
  client.on("close", () => product.destroy());
  product.on("close", () => client.destroy());
});
server.listen(0, "127.0.0.1", () => process.stdout.write(String(server.address().port) + "\n"));
