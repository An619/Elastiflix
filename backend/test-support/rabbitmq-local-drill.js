// Invoked by the disposable Docker harness only; credentials arrive on stdin.
// This creates a fixed queue and must NEVER be pointed at a real broker.
import amqp from "amqplib";
import { createConfirmedEventPublisher } from "../src/confirmedEventPublisher.js";

let connection, admin, channel, publisher;
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
const ensure = (value, message) => { if (!value) throw new Error(message); };
try {
  let raw = "";
  for await (const part of process.stdin) { raw += part; if (raw.length > 4096) throw new Error("invalid configuration"); }
  const {port, username, password} = JSON.parse(raw);
  ensure(Number.isInteger(port) && port > 0 && port < 65536 && /^test_[0-9a-f]{32}$/.test(username) && /^[0-9a-f]{64}$/.test(password), "invalid test configuration");
  const url = `amqp://${username}:${password}@127.0.0.1:${port}`;
  const deadline = Date.now() + 120000;
  while (!connection) {
    try { connection = await amqp.connect(url, {timeout: 3000}); }
    catch { if (Date.now() >= deadline) throw new Error("disposable broker did not become ready"); await delay(1000); }
  }
  connection.on("error", () => {});
  admin = await connection.createChannel();
  admin.on("error", () => {});
  channel = await connection.createConfirmChannel();
  channel.on("error", () => {});
  publisher = createConfirmedEventPublisher({channel, queue: "search_events_v2"});
  const eventId = "c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c1";
  const body = Buffer.from(JSON.stringify({eventId, schemaVersion: 1, count: 1, timestamp: "2026-01-01T00:00:00.000Z"}));
  ensure(await publisher.publish(body) === false, "unroutable message was not rejected");
  ensure(publisher.status().returned === 1, "mandatory return not observed");
  await admin.assertQueue("search_events_v2", {durable: true});
  ensure(await publisher.publish(body) === true, "routable message was not confirmed");
  const message = await admin.get("search_events_v2", {noAck: false});
  ensure(message && message.content.equals(body), "confirmed message was not received");
  ensure(message.properties.messageId === eventId && message.properties.deliveryMode === 2 &&
    message.properties.contentType === "application/json", "unexpected message properties");
  admin.ack(message);
  ensure((await admin.checkQueue("search_events_v2")).messageCount === 0, "synthetic queue was not drained");
  console.log("PASS: mandatory unroutable return failed; routable persistent event confirmed and was consumed with its stable ID.");
} catch {
  console.error("FAIL: disposable RabbitMQ drill failed; no broker credentials or event payload are printed.");
  process.exitCode = 1;
} finally {
  publisher?.dispose();
  try { await channel?.close(); } catch {}
  try { await admin?.close(); } catch {}
  try { await connection?.close(); } catch {}
}
