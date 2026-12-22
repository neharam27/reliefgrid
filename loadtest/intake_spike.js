// A flood night's worth of reports through the public intake: web form, SMS and WhatsApp.
//
//   k6 run loadtest/intake_spike.js -e RUN_ID=base -e TOTAL=10000 -e DURATION_MIN=10
//
// About TOTAL messages over DURATION_MIN minutes, with a burst at three times the usual rate for a
// fifth of the time. Each message has its own idempotency key; webhooks carry a real signature.
// A client that gets no answer, or a 5xx, tries again with the same key, as the app's outbox does.
// Every message the API acknowledged is printed as an ACCEPTED line, and
// backend/scripts/loadtest_verify.py checks each one against the database afterwards.

import http from "k6/http";
import { sleep } from "k6";
import { hmac } from "k6/crypto";
import exec from "k6/execution";
import { Counter } from "k6/metrics";
import { API, WEBHOOK_SECRET, message, phone, visitor } from "./lib.js";

const RUN = __ENV.RUN_ID || "run";
const TOTAL = Number(__ENV.TOTAL || 10000);
const MINUTES = Number(__ENV.DURATION_MIN || 10);
const STRICT = (__ENV.THRESHOLDS || "strict") === "strict";
const MAX_ATTEMPTS = 5;

// (share of the time, rate at the start, rate at the end) in units of the usual rate.
const SHAPE = [
  [0.05, 0, 1], // warm-up
  [0.5, 1, 1],
  [0.02, 1, 3], // the burst: 0.2 of the time in all
  [0.16, 3, 3],
  [0.02, 3, 1],
  [0.25, 1, 1],
];
const AREA_UNDER_SHAPE = SHAPE.reduce((sum, [share, from, to]) => sum + share * ((from + to) / 2), 0);
const PER_MINUTE = TOTAL / (MINUTES * AREA_UNDER_SHAPE);

export const options = {
  scenarios: {
    spike: {
      executor: "ramping-arrival-rate",
      timeUnit: "1m",
      startRate: 0,
      preAllocatedVUs: 150,
      maxVUs: 600,
      stages: SHAPE.map(([share, , to]) => ({
        duration: `${Math.round(share * MINUTES * 60)}s`,
        target: Math.round(to * PER_MINUTE),
      })),
    },
  },
  thresholds: STRICT
    ? {
        http_req_failed: ["rate<0.001"],
        "http_req_duration{kind:intake}": ["p(95)<300"],
        gave_up: ["count==0"],
      }
    : {},
  summaryTrendStats: ["avg", "min", "med", "p(90)", "p(95)", "p(99)", "max"],
};

// A 202 or 200 is an answer the app was built to give; anything else counts as a failure.
http.setResponseCallback(http.expectedStatuses(200, 202));

const acknowledged = new Counter("acknowledged");
const resent_ok = new Counter("resent_ok");
const resent_wrong = new Counter("resent_wrong");
const retried = new Counter("retried");
const gave_up = new Counter("gave_up");

function build(n) {
  const key = `${RUN}-${n}`;
  const kind = n % 4; // half form, a quarter each of SMS and WhatsApp
  if (kind >= 2) {
    const body = JSON.stringify({
      phone: phone(n),
      description: message(n),
      need_types: n % 3 === 0 ? ["food", "water"] : ["rescue"],
      people_count: (n % 6) + 1,
    });
    return {
      channel: "web_form",
      key,
      url: `${API}/intake/form`,
      body,
      headers: {
        "Content-Type": "application/json",
        "Idempotency-Key": key,
        "X-Forwarded-For": visitor(n),
      },
    };
  }
  const body = JSON.stringify({ from: phone(n), body: message(n), message_id: key });
  return {
    channel: kind === 0 ? "sms" : "whatsapp",
    key,
    url: `${API}/intake/webhook/${kind === 0 ? "sms" : "whatsapp"}`,
    body,
    headers: {
      "Content-Type": "application/json",
      "X-ReliefGrid-Signature": `sha256=${hmac("sha256", WEBHOOK_SECRET, body, "hex")}`,
    },
  };
}

function post(m) {
  return http.post(m.url, m.body, {
    headers: m.headers,
    timeout: "15s",
    tags: { kind: "intake", channel: m.channel },
  });
}

export default function () {
  const n = exec.scenario.iterationInTest;
  const m = build(n);
  let response = post(m);
  let attempt = 1;
  while ((response.status === 0 || response.status >= 500) && attempt < MAX_ATTEMPTS) {
    retried.add(1);
    sleep(0.5 * 2 ** (attempt - 1)); // 0.5, 1, 2, 4 seconds
    response = post(m);
    attempt += 1;
  }
  if (response.status !== 202 && response.status !== 200) {
    gave_up.add(1);
    console.log(`GAVE_UP ${m.channel} ${m.key} ${response.status}`);
    return;
  }
  acknowledged.add(1);
  console.log(`ACCEPTED ${m.channel} ${m.key} ${response.status} ${Date.now()}`);

  // Now and then the client never saw the answer and sends the same message again.
  if (n % 50 === 0) {
    const again = post(m);
    if (again.status === 200) resent_ok.add(1);
    else resent_wrong.add(1);
  }
}
