import ElasticsearchAPIConnector from "@elastic/search-ui-elasticsearch-connector";
import { elasticsearchConnectorOptions } from "./elasticsearchConnectorOptions.js";

const SearchConnector = new ElasticsearchAPIConnector(elasticsearchConnectorOptions());

export default SearchConnector;