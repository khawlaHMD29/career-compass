import { errorMessage, NETWORK_ERROR_MESSAGE } from "./errorMessage.mjs";

const fastApi422 = {
  detail: [
    { type: "string_too_short", loc: ["body", "message"], msg: "String should have at least 1 character", input: "" },
  ],
};
const GENERIC = "The request could not be completed.";

const cases = [
  ["the network failure message is readable", () => NETWORK_ERROR_MESSAGE.includes("server") && !NETWORK_ERROR_MESSAGE.includes("fetch")],
  ["a string detail is shown", () => errorMessage({ detail: "Please upload a PDF CV." }, 400) === "Please upload a PDF CV."],
  ["a FastAPI 422 list never becomes [object Object]", () => {
    const message = errorMessage(fastApi422, 422);
    return !message.includes("[object") && message.includes("not valid");
  }],
  ["a list detail on another status gets the generic message", () => errorMessage(fastApi422, 400) === GENERIC],
  ["a missing payload gets the generic message", () => errorMessage(undefined, 500) === GENERIC],
  ["a null payload gets the generic message", () => errorMessage(null, 500) === GENERIC],
  ["429 with no detail gets the rate limit message", () => errorMessage({}, 429).includes("Too many requests")],
  ["an object detail gets the generic message", () => errorMessage({ detail: { a: 1 } }, 400) === GENERIC],
  ["a very long detail is not shown", () => errorMessage({ detail: "x".repeat(301) }, 400) === GENERIC],
  ["a blank detail falls back", () => errorMessage({ detail: "   " }, 400) === GENERIC],
];

let failed = 0;
for (const [name, run] of cases) {
  let ok = false;
  try {
    ok = run();
  } catch {
    ok = false;
  }
  console.log((ok ? "[PASS] " : "[FAIL] ") + name);
  if (!ok) failed += 1;
}
if (failed) {
  console.log("FAILED: " + failed + " check(s)");
  process.exit(1);
}
console.log("ALL ERROR MESSAGE CHECKS PASSED");
