# Give the hosted service its own trust boundary

**Accepted.** The local analysis API accepts filesystem inputs for a developer’s own checkout. A hosted process must serve the scoped API alone. Bind requests to the authenticated team and its installation, check token scopes and use repository identifiers from that installation. Restrict local development paths to the configured root.

A hidden UI cannot enforce access on an HTTP endpoint. Enforce ownership again when persisting records so a conflicting registration cannot transfer an existing repository. Persist single-use OAuth state and reject unsigned webhook traffic when the verification secret is absent. Test with two distinct tenants.
