import React from "react";
import { vi } from "vitest";
import { render, screen, waitFor, fireEvent, cleanup } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { validSearchRequest } from "../../../backend/src/searchRequestValidation.js";

const captured = vi.hoisted(() => ({ searches: [], autocomplete: [] }));
vi.mock("../services/SearchConnector", () => ({ default: {
  onSearch: async (state, queryConfig) => {
    captured.searches.push(JSON.parse(JSON.stringify({ state, queryConfig })));
    return { results: [], totalResults: 0, totalPages: 0, pagingStart: 0, pagingEnd: 0, facets: {} };
  },
  onAutocomplete: async (state, queryConfig) => {
    captured.autocomplete.push(JSON.parse(JSON.stringify({ state, queryConfig })));
    return { autocompletedResults: [], autocompletedSuggestions: {}, autocompletedResultsRequestId: "", autocompletedSuggestionsRequestId: "" };
  },
} }));
import SearchPage from "../components/SearchPage";
import Popular from "../components/Popular";
import Recent from "../components/Recent";
import Header from "../components/Header";
import Movie from "../components/Movie";
import SearchBar from "../components/SearchBar";

afterEach(() => { cleanup(); captured.searches.length = 0; captured.autocomplete.length = 0; });

for (const [name, Component, route] of [
  ["search page", SearchPage, "/search?q=synthetic"], ["popular", Popular, "/home"],
  ["recent", Recent, "/home"], ["featured", Header, "/home"], ["movie", Movie, "/movie?id=123"],
]) {
  it(`accepts the real ${name} component's initial Search UI request`, async () => {
    render(<MemoryRouter initialEntries={[route]}><Component /></MemoryRouter>);
    await waitFor(() => expect(captured.searches.length).toBeGreaterThan(0));
    for (const payload of captured.searches) expect(validSearchRequest(payload), JSON.stringify(payload)).toBe(true);
  });
}

it("accepts the real search bar autocomplete request", async () => {
  render(<MemoryRouter><SearchBar /></MemoryRouter>);
  fireEvent.change(screen.getByPlaceholderText(/search by title/i), { target: { value: "synthetic" } });
  await waitFor(() => expect(captured.autocomplete.length).toBeGreaterThan(0), { timeout: 3000 });
  for (const payload of captured.autocomplete) expect(validSearchRequest(payload, true), JSON.stringify(payload)).toBe(true);
});

it("accepts real Search UI facet and pagination interactions", async () => {
  const { SearchDriver } = await import("@elastic/search-ui");
  const driver = new SearchDriver({
    trackUrlState: false,
    apiConnector: { onSearch: async (state, queryConfig) => {
      captured.searches.push(JSON.parse(JSON.stringify({ state, queryConfig })));
      return { results: [], totalResults: 0, totalPages: 0, pagingStart: 0, pagingEnd: 0, facets: {} };
    } },
    searchQuery: { search_fields: { title: {} }, facets: { genres: { type: "value", size: 5 }, runtime: { type: "range", ranges: [{ from: 0, to: 60, name: "Short" }] } }, disjunctiveFacets: ["genres"] },
  });
  driver.actions.addFilter("genres", "Animation", "any");
  await waitFor(() => expect(captured.searches.length).toBeGreaterThan(0));
  driver.actions.addFilter("runtime", { from: 0, to: 60, name: "Short" }, "all");
  await waitFor(() => expect(captured.searches.length).toBeGreaterThan(1));
  driver.actions.setCurrent(3);
  await waitFor(() => expect(captured.searches.length).toBeGreaterThan(2));
  for (const payload of captured.searches) expect(validSearchRequest(payload), JSON.stringify(payload)).toBe(true);
  driver.tearDown();
});
