import ElasticsearchAPIConnector from "@elastic/search-ui-elasticsearch-connector";
import { elasticsearchConnectorOptions } from "./elasticsearchConnectorOptions.js";

const SemanticConnector = new ElasticsearchAPIConnector(elasticsearchConnectorOptions(), (requestBody, requestState, queryConfig) => {

    if (!requestState.searchTerm) return requestBody;

    const body = {
      query: {
        semantic: {
          field: "plot_elser",
          query: requestState.searchTerm
        }
      }
    }

    requestBody.query = body.query;
    delete requestBody.sort;

    return requestBody;
  });

export default SemanticConnector;