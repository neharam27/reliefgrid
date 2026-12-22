// Many volunteers reaching for the same few tasks at once.
//
//   k6 run loadtest/claim_storm.js -e TASKS_FILE=/out/tasks.json
//
// 25 volunteers each try to claim every task, with 50 requests in flight at a time. Exactly one
// attempt on each task may win. Every attempt is printed as a CLAIM line, and
// backend/scripts/loadtest_verify.py claims checks them against the database.

import http from "k6/http";
import exec from "k6/execution";
import { API } from "./lib.js";

const PASSWORD = __ENV.DEMO_PASSWORD || "demo-password";
const TASKS = JSON.parse(open(__ENV.TASKS_FILE || "/out/tasks.json")).tasks;
const LOGINS = ["boat@demo", "van@demo", "walk@demo"];
for (let n = 4; n <= 25; n += 1) LOGINS.push(`vol${String(n).padStart(2, "0")}@demo`);

export const options = {
  scenarios: {
    storm: {
      executor: "shared-iterations",
      vus: 50,
      iterations: TASKS.length * LOGINS.length,
      maxDuration: "5m",
    },
  },
  // No latency threshold: the plan asks for 0 double claims, and that is checked in SQL. Latency
  // with 50 requests in flight against one API process is reported, not judged.
  summaryTrendStats: ["avg", "min", "med", "p(90)", "p(95)", "p(99)", "max"],
};

// 200 wins (or repeats a win), 409 is "someone else got there first": both are right answers.
http.setResponseCallback(http.expectedStatuses(200, 409));

export function setup() {
  return LOGINS.map((login) => {
    const response = http.post(
      `${API}/auth/login`,
      JSON.stringify({ login, password: PASSWORD }),
      { headers: { "Content-Type": "application/json" } },
    );
    if (response.status !== 200) {
      exec.test.abort(`could not sign in as ${login}: ${response.status} ${response.body}`);
    }
    const body = response.json();
    return { token: body.access_token, id: body.user.id };
  });
}

export default function (volunteers) {
  const i = exec.scenario.iterationInTest;
  const task = TASKS[Math.floor(i / volunteers.length)];
  const volunteer = volunteers[i % volunteers.length];
  const response = http.post(`${API}/requests/${task}/claim`, null, {
    headers: { Authorization: `Bearer ${volunteer.token}` },
    tags: { kind: "claim" },
  });
  console.log(`CLAIM ${task} ${volunteer.id} ${response.status}`);
}
