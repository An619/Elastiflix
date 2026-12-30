// Bounds and allowlists for the anonymous Search UI endpoints. These limits are
// initial safeguards, not a substitute for an ingress rate/abuse control.
const RESULT_FIELDS = new Set(["id", "title", "overview", "plot", "poster_path", "backdrop_path", "release_date", "cast", "workaround-popular"]);
const SEARCH_FIELDS = new Set(["title", "overview", "plot"]);
const FACET_FIELDS = new Set(["spoken_languages", "cast", "genres", "production_companies", "runtime", "user_score"]);
const FILTER_FIELDS = new Set(["id", ...FACET_FIELDS]);
const SORT_FIELDS = new Set(["release_date", "popularity"]);
const record = v => v !== null && typeof v === "object" && !Array.isArray(v) && Object.getPrototypeOf(v) === Object.prototype;
const keysOnly = (o, allowed) => record(o) && Object.keys(o).every(k => allowed.includes(k));
const boundedInt = (v, min, max) => Number.isSafeInteger(v) && v >= min && v <= max;
const text = (v, max = 256) => typeof v === "string" && v.length <= max;
const optional = (value, test) => value === undefined || test(value);

function structuralBounds(root) {
  let count = 0;
  const visit = (v, depth) => {
    if (++count > 512 || depth > 9) return false;
    if (v === null || typeof v === "boolean") return true;
    if (typeof v === "number") return Number.isFinite(v);
    if (typeof v === "string") return text(v, 512);
    if (Array.isArray(v)) return v.length <= 30 && v.every(x => visit(x, depth + 1));
    if (!record(v)) return false;
    const entries = Object.entries(v);
    return entries.length <= 30 && entries.every(([k, item]) => text(k, 64) && !["__proto__", "prototype", "constructor"].includes(k) && visit(item, depth + 1));
  };
  return visit(root, 0);
}

function validRange(value) {
  const endpoint = x => typeof x === "number" && Number.isFinite(x) && Math.abs(x) <= 1000000;
  return keysOnly(value, ["from", "to", "name"]) && (value.from !== undefined || value.to !== undefined) &&
    optional(value.from, endpoint) && optional(value.to, endpoint) && optional(value.name, v => text(v, 100));
}
function validFilter(filter) {
  return keysOnly(filter, ["field", "values", "type", "persistent"]) && FILTER_FIELDS.has(filter.field) &&
    Array.isArray(filter.values) && filter.values.length > 0 && filter.values.length <= 10 &&
    filter.values.every(v => (text(v, 256) && v.length > 0) || (typeof v === "number" && Number.isFinite(v)) || validRange(v)) &&
    optional(filter.type, v => ["any", "all", "none"].includes(v)) && optional(filter.persistent, v => typeof v === "boolean");
}
const validFilters = v => Array.isArray(v) && v.length <= 12 && v.every(validFilter);

function validFields(value, allowed, validate) {
  return record(value) && Object.keys(value).length <= allowed.size && Object.entries(value).every(([field, options]) => allowed.has(field) && validate(options));
}
function validSearchFields(value) {
  return validFields(value, SEARCH_FIELDS, v => keysOnly(v, ["weight"]) && optional(v.weight, x => boundedInt(x, 1, 10)));
}
function validResultFields(value) {
  return validFields(value, RESULT_FIELDS, v => keysOnly(v, ["raw", "snippet"]) && Object.values(v).every(option =>
    keysOnly(option, ["size", "fallback"]) && optional(option.size, x => boundedInt(x, 1, 1024)) && optional(option.fallback, x => typeof x === "boolean")));
}
function validFacets(value) {
  return validFields(value, FACET_FIELDS, v => keysOnly(v, ["type", "size", "ranges"]) && ["value", "range"].includes(v.type) &&
    optional(v.size, x => boundedInt(x, 1, 20)) && optional(v.ranges, x => Array.isArray(x) && x.length <= 10 && x.every(validRange)) &&
    (v.type !== "range" || Array.isArray(v.ranges)));
}
function validSearchConfig(value) {
  if (!keysOnly(value, ["search_fields", "result_fields", "facets", "disjunctiveFacets", "filters", "resultsPerPage", "result_size", "fuzziness"])) return false;
  return optional(value.search_fields, validSearchFields) && optional(value.result_fields, validResultFields) &&
    optional(value.facets, validFacets) && optional(value.disjunctiveFacets, x => Array.isArray(x) && x.length <= 6 && x.every(f => FACET_FIELDS.has(f))) &&
    optional(value.filters, validFilters) && optional(value.resultsPerPage, x => boundedInt(x, 1, 50)) &&
    optional(value.result_size, x => boundedInt(x, 1, 50)) && optional(value.fuzziness, x => typeof x === "boolean");
}
function validAutocompleteConfig(value) {
  return keysOnly(value, ["results"]) && optional(value.results, x => keysOnly(x, ["resultsPerPage", "result_fields", "search_fields"]) &&
    optional(x.resultsPerPage, n => boundedInt(n, 1, 10)) && optional(x.result_fields, validResultFields) && optional(x.search_fields, validSearchFields));
}
function validState(state, autocomplete) {
  if (!keysOnly(state, ["searchTerm", "current", "resultsPerPage", "filters", "sortField", "sortDirection", "sortList"])) return false;
  const validSort = x => keysOnly(x, ["field", "direction"]) && SORT_FIELDS.has(x.field) && ["asc", "desc"].includes(x.direction);
  return optional(state.searchTerm, x => text(x, 256)) && optional(state.current, x => boundedInt(x, 1, 500)) &&
    optional(state.resultsPerPage, x => boundedInt(x, 1, autocomplete ? 10 : 50)) &&
    (state.current === undefined || state.resultsPerPage === undefined || state.current * state.resultsPerPage <= 10000) &&
    optional(state.filters, validFilters) && optional(state.sortField, x => x === "" || SORT_FIELDS.has(x)) &&
    optional(state.sortDirection, x => ["", "asc", "desc"].includes(x)) &&
    optional(state.sortList, x => Array.isArray(x) && x.length <= 2 && x.every(validSort));
}

export function validSearchRequest(body, autocomplete = false) {
  return keysOnly(body, ["state", "queryConfig"]) && structuralBounds(body) &&
    optional(body.state, state => validState(state, autocomplete)) &&
    optional(body.queryConfig, autocomplete ? validAutocompleteConfig : validSearchConfig);
}

export function validateSearchRequest(autocomplete = false) {
  return (req, res, next) => {
    if (!validSearchRequest(req.body ?? {}, autocomplete)) return res.status(400).json({ error: "invalid_search_request" });
    next();
  };
}
