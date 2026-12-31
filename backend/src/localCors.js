// Local CORS is opt-in. Environment values are strings, so "false" must not
// accidentally enable development origins in a production deployment.
export function localCorsEnabled(value) {
  return typeof value === "string" && ["1", "true"].includes(value.trim().toLowerCase());
}
