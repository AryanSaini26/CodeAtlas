# Keep graph reads independent of publication

**Accepted.** Each repository has a SQLite graph. CLI reports, PR analysis, MCP and HTTP queries open existing graphs read-only and skip schema creation. Run `stratum index` to migrate a graph from an older release. The writer uses WAL and a five-second busy timeout. The hosted metadata store keeps a connection per thread. A reentrant lock protects connection creation and shutdown. SQLite coordinates writers.

A shared writer connection on the query path would couple reads to migrations and writes. A network graph service would add deployment and backup requirements for local CLI users. Keep the database and WAL on the same local volume. Long readers can delay checkpoints, so monitor WAL size and end read transactions promptly.

A one-shot CLI report on a missing index uses an empty in-memory graph. Local HTTP and MCP services initialize a missing file once, then open a reader so future publications become visible. Hosted startup skips the local graph entirely.

CLI and MCP statistics pin one snapshot through the count and breakdown queries. An indexer can publish during a report without mixing revisions in the response. The next report sees the new revision.
