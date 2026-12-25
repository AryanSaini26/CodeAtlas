# Measure queue delay before adding workers

**Accepted for the current deployment.** A worker processes queued syncs and a graph admits one writer at a time. Offloading blocking calls keeps HTTP handlers responsive. It does not multiply indexing capacity.

At 100× arrivals, the first predicted bottleneck is the sync queue whenever arrival rate exceeds completed syncs per second. Measure oldest pending age, parse duration, writer wait and temporary disk consumption separately. This is a capacity hypothesis, not a load-test result.

Avoid starting replicas against the same checkout. If queue age grows persistently, partition by repository, assign one fenced writer per partition and bound total concurrent parses. Test interrupted publication before increasing replicas.
