import http from "k6/http";
import { SharedArray } from "k6/data";
import { Counter } from "k6/metrics";

const status202 = new Counter("status_202");
const status429 = new Counter("status_429");
const status401 = new Counter("status_401");
const status5xx = new Counter("status_5xx");
const statusOther = new Counter("status_other");

const tokens = new SharedArray("tokens", function () {
  return JSON.parse(open("/tokens/.loadtest_tokens.json"));
});

export const options = {
  scenarios: {
    fifty_users_one_job_each: {
      executor: "per-vu-iterations",
      vus: 50,
      iterations: 1,
      maxDuration: "2m",
    },
  },
};

const targetUrl = __ENV.TARGET_URL || "http://web:80/api/generate";
const runTag = __ENV.RUN_TAG || "lt50";

export default function () {
  const token = tokens[(__VU - 1) % tokens.length];
  const idemKey = `${runTag}-vu-${__VU}-iter-${__ITER}`;
  const payload = JSON.stringify({ prompt: `loadtest job ${__VU}` });
  const params = {
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
      "Idempotency-Key": idemKey,
    },
  };
  const res = http.post(targetUrl, payload, params);

  if (res.status === 202) {
    status202.add(1);
  } else if (res.status === 429) {
    status429.add(1);
  } else if (res.status === 401) {
    status401.add(1);
  } else if (res.status >= 500) {
    status5xx.add(1);
  } else {
    statusOther.add(1);
  }
}
