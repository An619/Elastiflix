// Invoked only by the disposable local Docker security drill; credentials are
// synthetic and passed over stdin, never as command-line arguments.
import Connector from "@elastic/search-ui-elasticsearch-connector";
import { createSecureElasticsearchTransport } from "../src/secureElasticsearchTransport.js";

let input = "";
for await (const chunk of process.stdin) input += chunk;
const { port, ca, apiKey } = JSON.parse(input);
if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error("Invalid test port");
const apiClient = createSecureElasticsearchTransport({
  host: `https://127.0.0.1:${port}`, index: "synthetic-movies", apiKey, ca
});
const connector = new Connector({ index: "synthetic-movies", apiClient });
const response = await connector.onSearch(
  { searchTerm: "Synthetic", current: 1, resultsPerPage: 10 },
  { search_fields: { title: {} }, result_fields: { title: { raw: {} } } }
);
if (!response.results.some(item => item.title?.raw === "Synthetic One")) {
  throw new Error("Synthetic Search UI result missing");
}
console.log("PASS: actual Search UI connector and custom TLS transport searched disposable Elasticsearch.");
