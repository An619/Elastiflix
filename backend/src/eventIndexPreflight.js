// Fail-closed check of one index metadata response. This is a point-in-time
// check, not a lock: operators must prevent later mapping/alias/index changes.
const FIELDS = Object.freeze({eventId: "keyword", schemaVersion: "integer", count: "long", timestamp: "date", sha256: "keyword"});
const object = value => value !== null && typeof value === "object" && !Array.isArray(value);
const exactKeys = (value, keys) => object(value) &&
  Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));

export function isExpectedEventIndex(result, index) {
  if (!exactKeys(result, [index])) return false;
  const details = result[index];
  if (!object(details) || !object(details.aliases) || Object.keys(details.aliases).length !== 0) return false;
  const mapping = details.mappings;
  if (!exactKeys(mapping, ["dynamic", "properties"]) || mapping.dynamic !== "strict" ||
      !exactKeys(mapping.properties, Object.keys(FIELDS))) return false;
  return Object.entries(FIELDS).every(([name, type]) => {
    const field = mapping.properties[name];
    return exactKeys(field, ["type"]) && field.type === type;
  });
}
