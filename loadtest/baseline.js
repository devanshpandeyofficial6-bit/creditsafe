import http from "k6/http";
import { sleep } from "k6";
import { Counter } from "k6/metrics";

const status200 = new Counter("status_200");
const status401 = new Counter("status_401");
const status429 = new Counter("status_429");
const status5xx = new Counter("status_5xx");
const statusOther = new Counter("status_other");

export const options = {
  vus: 50,
  duration: "30s",
};

const targetUrl = __ENV.TARGET_URL || "http://web:80/api/credits";
const authToken = __ENV.API_TOKEN || "";

export default function () {
  const params = authToken
    ? { headers: { Authorization: `Bearer ${authToken}` } }
    : {};
  const res = http.get(targetUrl, params);

  if (res.status === 200) {
    status200.add(1);
  } else if (res.status === 401) {
    status401.add(1);
  } else if (res.status === 429) {
    status429.add(1);
  } else if (res.status >= 500) {
    status5xx.add(1);
  } else {
    statusOther.add(1);
  }
  sleep(0.1);
}
