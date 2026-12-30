import { EventEmitter } from "node:events";
import { test } from "node:test";
import assert from "node:assert/strict";
import { createConfirmedEventPublisher } from "../src/confirmedEventPublisher.js";

const event = n => Buffer.from(JSON.stringify({ eventId: `c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c${n}`,
  schemaVersion: 1, count: 1, timestamp: "2026-01-01T00:00:00.000Z" }));
class FakeConfirmChannel extends EventEmitter {
  sent = [];
  accept = true;
  sendToQueue(queue, body, options, callback) { this.sent.push({ queue, body, options, callback }); return this.accept; }
  waitForConfirms() {}
}
const setup = () => { const channel = new FakeConfirmChannel(); return { channel, publisher: createConfirmedEventPublisher({ channel, queue: "search_events_v2" }) }; };

test("waits for the confirm and supplies persistent mandatory routing and stable ID", async () => {
  const { channel, publisher } = setup();
  const body = event("1"), original = body.toString();
  const first = publisher.publish(body);
  body.fill(0);
  assert.equal(channel.sent.length, 1);
  assert.equal(channel.sent[0].body.toString(), original);
  assert.equal(channel.sent[0].queue, "search_events_v2");
  assert.deepEqual(channel.sent[0].options, { persistent: true, mandatory: true, contentType: "application/json", messageId: "c99c7991-a39f-4f37-bf0b-8b6e7c4ed0c1" });
  assert.equal(publisher.status().inFlight, true);
  assert.equal(await publisher.publish(event("2")), false);
  channel.sent[0].callback(null);
  assert.equal(await first, true);
  assert.deepEqual(publisher.status(), { closed: false, inFlight: false, confirmed: 1, failed: 0, returned: 0, busy: 1 });
  publisher.dispose();
  channel.emit("close");
});

test("broker backpressure is not treated as a negative confirm", async () => {
  const { channel, publisher } = setup();
  channel.accept = false;
  const pending = publisher.publish(event("1"));
  assert.equal(publisher.status().inFlight, true);
  channel.sent[0].callback(null);
  assert.equal(await pending, true);
  publisher.dispose();
  channel.emit("close");
});

test("mandatory return fails closed and a late old confirm cannot settle a new event", async () => {
  const { channel, publisher } = setup();
  const first = publisher.publish(event("1"));
  channel.emit("return", { content: Buffer.from("synthetic-private") });
  assert.equal(await publisher.publish(event("2")), false);
  channel.sent[0].callback(null);
  assert.equal(await first, false);
  const second = publisher.publish(event("2"));
  channel.sent[0].callback(null);
  assert.equal(publisher.status().inFlight, true);
  channel.sent[1].callback(null);
  assert.equal(await second, true);
  assert.equal(publisher.status().returned, 1);
  assert.doesNotMatch(JSON.stringify(publisher.status()), /synthetic-private/);
  publisher.dispose();
  channel.emit("close");
});

test("nack, synchronous send failure, close, error and disposal do not claim delivery", async () => {
  for (const reason of ["nack", "throw", "close", "error", "dispose"]) {
    const { channel, publisher } = setup();
    if (reason === "throw") channel.sendToQueue = () => { throw new Error("synthetic-private"); };
    const pending = publisher.publish(event("1"));
    if (reason === "nack") channel.sent[0].callback(new Error("synthetic-private"));
    if (reason === "close") channel.emit("close");
    if (reason === "error") channel.emit("error", new Error("synthetic-private"));
    if (reason === "dispose") publisher.dispose();
    assert.equal(await pending, false, reason);
    assert.equal(publisher.status().confirmed, 0);
    assert.doesNotMatch(JSON.stringify(publisher.status()), /synthetic-private/);
    publisher.dispose();
    channel.emit("close");
  }
});

test("missing confirms remain single-flight; invalid payload and unsupported channels fail closed", async () => {
  const { channel, publisher } = setup();
  assert.equal(await publisher.publish(Buffer.from("not an event")), false);
  const pending = publisher.publish(event("1"));
  assert.equal(await publisher.publish(event("2")), false);
  assert.equal(publisher.status().inFlight, true);
  publisher.dispose();
  assert.equal(await pending, false);
  // Shutdown errors are consumed until the channel actually closes.
  channel.emit("error", new Error("private"));
  channel.emit("close");
  assert.equal(channel.listenerCount("error"), 0);
  assert.equal(await publisher.publish(event("2")), false);
  assert.throws(() => createConfirmedEventPublisher({ channel, queue: "search_events" }), /invalid/);
  assert.throws(() => createConfirmedEventPublisher({ channel: new EventEmitter(), queue: "search_events_v2" }), /invalid/);
});
