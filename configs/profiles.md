# Settings profiles

| Setting | Elasticsearch 9.6.0, out of the box | Elasticsearch 9.6.0, matched | Managed OpenSearch 3.8.0, as delivered | Managed OpenSearch 3.8.0, matched |
|---|---|---|---|---|
| Heap | 3,880 MB, chosen by Elasticsearch | 3 GB, `ES_JAVA_OPTS` | 3 GB, set by the platform | 3 GB, unchanged |
| Security and HTTPS | on, image default | on, image default | on, platform default | on, platform default |
| Primary shards | 1, default | 1, explicit | 1, default | 1, explicit |
| Replicas | 1, default, unassigned on one node | 0, explicit | 1, default, unassigned on one node | 0, explicit |
| `refresh_interval` | default | `1s`, explicit | default | `1s`, explicit |
| Host setting | `vm.max_map_count=1048576` | same | set by the platform | same |
| Vector index | `dense_vector` with cosine, no `index_options` | `hnsw`, m 16, ef_construction 100, num_candidates 100 | `knn_vector` with cosine, no `method` | Lucene `hnsw`, m 16, ef_construction 100, ef_search 100 |

Vector indexes use 1 primary shard and 0 replicas in every profile.
A `refresh_interval` of `-1` was set only for the load runs marked `-1`.
