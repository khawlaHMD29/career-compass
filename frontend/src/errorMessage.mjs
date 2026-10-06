// Turns a server error response into a message that is safe and readable.
// FastAPI sends a STRING in "detail" for our own errors, and a LIST of objects
// for validation errors (HTTP 422). A list must never be shown as text.
export const NETWORK_ERROR_MESSAGE = "Could not reach the server. Check that it is running, then try again.";

export function errorMessage(payload, status) {
  const detail = payload && payload.detail;
  if (typeof detail === "string" && detail.trim() && detail.length <= 300) {
    return detail.trim();
  }
  if (status === 422) {
    return "Some of the information was not valid. Please check it and try again.";
  }
  if (status === 429) {
    return "Too many requests. Please wait a minute and try again.";
  }
  return "The request could not be completed.";
}
