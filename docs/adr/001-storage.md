# Keep graph reads independent of publication

**Accepted.** Each repository has a SQLite graph. A hosted query opens the existing file in read-only mode and skips schema creation. The writer uses WAL and a five-second busy timeout. On the hosted metadata connection, a reentrant lock serializes work across request threads. It cannot coordinate separate processes.

A shared writer connection on the query path would couple reads to migrations and writes. A network graph service would add deployment and backup requirements for local CLI users. Keep the database and WAL on the same local volume. Long readers can delay checkpoints, so monitor WAL size and end read transactions promptly.
