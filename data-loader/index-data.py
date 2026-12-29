
import json
import os
import argparse
import gzip
from elasticsearch import Elasticsearch, helpers
from tqdm import tqdm

def actions_generator(movies_json, index_name):
    for movie in movies_json:
        # The UI facet is `user_score`, but the source data only has
        # TMDB `vote_average` (same 0-10 scale). Derive it here so the
        # facet is not empty when this loader is used.
        if "user_score" not in movie and movie.get("vote_average") is not None:
            try:
                movie["user_score"] = float(movie["vote_average"])
            except (TypeError, ValueError):
                pass
        # Mapping expects `id` as keyword; source has integers.
        if movie.get("id") is not None:
            movie["id"] = str(movie["id"])
        movie["_index"] = index_name
        movie["_id"] = movie['id']
        yield movie

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--data_folder', default='movies')
    parser.add_argument('--es_host', required=True)
    parser.add_argument('--index_name', default='elastiflix-movies')
    parser.add_argument('--template_path', required=True)
    args = parser.parse_args()

    es_client = Elasticsearch(hosts=args.es_host, request_timeout=300)

    # Never replace an existing index in place: that can interrupt searches and
    # destroy the only current copy. Use a fresh index and a separately reviewed
    # validation/cutover plan instead. Elasticsearch's create also fails if a
    # concurrent process creates the name after this check.
    if es_client.indices.exists(index=args.index_name):
        raise RuntimeError("target index already exists; choose a new index name; no index was deleted")

    print(f"Reading template from {args.template_path}")
    with open(args.template_path, 'r', encoding='utf-8') as f:  # NOSONAR - operator-supplied CLI path is the point of the tool; no untrusted input reaches open()
        template = json.load(f)

    # Extract just the mappings part from the template
    mappings = template['template']['mappings']

    # Validate the seed before creating any index, including duplicate IDs that
    # would otherwise silently overwrite earlier documents during bulk indexing.
    movies_file_path = os.path.join(args.data_folder, "movies.json.gz")
    with gzip.open(movies_file_path, 'rt', encoding='utf-8') as file:
        movies_json = json.load(file)
    if not isinstance(movies_json, list) or not movies_json:
        raise ValueError("movie dataset must be a nonempty array")
    ids = set()
    for movie in movies_json:
        movie_id = movie.get("id") if isinstance(movie, dict) else None
        if isinstance(movie_id, bool) or not isinstance(movie_id, (int, str)) or not str(movie_id).strip():
            raise ValueError("each movie must have a nonempty string or integer ID")
        movie_id = str(movie_id)
        if movie_id in ids:
            raise ValueError("movie dataset contains duplicate IDs")
        ids.add(movie_id)

    print(f"Creating index {args.index_name} with proper mappings...")
    es_client.indices.create(index=args.index_name, mappings=mappings)

    print("Indexing data into Elasticsearch...")
    progress = tqdm(unit="docs", total=len(movies_json))
    failures = 0
    processed = 0
    for ok, _ in helpers.parallel_bulk(
        es_client, actions_generator(movies_json, args.index_name),
        chunk_size=500, raise_on_error=False,
    ):
        progress.update(1)
        processed += 1
        if not ok:
            failures += 1

    # A partially populated index is not a successful recovery. Do not delete
    # it automatically; the operator must inspect it and approve any cleanup.
    if failures or processed != len(movies_json):
        raise RuntimeError(
            f"bulk indexing incomplete: {failures} failures, {processed} of {len(movies_json)} results; index may be incomplete"
        )
    print("\nAll tasks completed successfully.")

if __name__ == "__main__":
    main()
