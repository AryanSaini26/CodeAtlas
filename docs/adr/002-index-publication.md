# Stage parsing before acquiring the writer

**Accepted.** Snapshot the connection’s data version, parse changes into a spool that spills to disk after 8 MiB, and acquire the SQLite writer transaction only for publication. If another connection committed in the meantime, discard the stale plan. A transaction failure rolls back the graph changes together.

Holding the writer for every parse serialized unrelated work. An unbounded list of parsed files made peak memory depend on repository size. The spool trades memory for temporary disk space. A failed sync must surface to the caller and be retried from a fresh snapshot. A reader may see the prior graph while the next one is built.
