// node --test infra/n8n/ops-tick-retry.test.mjs
// King 21 Dec 2026: a dropped idle keep-alive connection (Caddy "EOF", 502 after ~1.5 ms) must not become a failed
// tick. The four background ticks retry once after 5 seconds. Money jobs are intentionally not in this list.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const TICKS = {
  'tickets-issue.json': ['Issue Paid Ticket Orders'],
  'tickets-release.json': ['Release Stale Ticket Holds'],
  'reservation-sweeper.json': ['Sweep Expired Reservations'],
  'notification-dispatch.json': ['Dispatch Outbox Batch', 'Send Web Push Batch'],
};

for (const [file, names] of Object.entries(TICKS)) {
  for (const name of names) {
    test(`${file} / ${name} retries once after 5 seconds`, () => {
      const wf = JSON.parse(readFileSync(new URL(`./${file}`, import.meta.url), 'utf8'));
      const n = wf.nodes.find((x) => x.name === name);
      assert.ok(n, 'node exists');
      assert.equal(n.type, 'n8n-nodes-base.httpRequest');
      assert.equal(n.retryOnFail, true);
      assert.equal(n.maxTries, 2, 'one retry only');
      assert.equal(n.waitBetweenTries, 5000);
    });
  }
}

test('retry list matches the ticks the alert router treats as background (so a retried blip is not re-alerted)', () => {
  const router = readFileSync(new URL('./ops-alert-router.json', import.meta.url), 'utf8');
  for (const label of ['Stock sweeper tick', 'Issue Paid Ticket Orders', 'Notification dispatch tick', 'Release Stale Ticket Holds']) {
    assert.ok(router.includes(label), label);
  }
});
