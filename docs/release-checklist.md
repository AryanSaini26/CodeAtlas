# Release checks

1. Confirm the tag matches the version in the project metadata. Wait for all Python versions, CLI smoke tests, frontend and VSIX builds. Recheck the packaged wheel from outside the checkout.
2. Verify the example against a public commit. Check the packet size, SHA and the first missed suggestion. Include the failed example in release notes.
3. Keep installation instructions pointed at GitHub. The PyPI project named `codeatlas` is unrelated. Before any registry release, verify ownership of `stratum-investigator`, configure a trusted publisher and enable the repository variable `STRATUM_PYPI_ENABLED` only after approval. Check the resulting wheel and sdist before advertising them.
4. The Homebrew formula tracks HEAD. Test on macOS before distributing it. A future stable formula needs a verified URL and digest of the published source.
5. Test the VSIX in a trusted workspace and an untrusted one. Verify publisher access before marketplace publication. For MCP, check the package identity, run a stdio call and verify namespace ownership before submitting the listing.
6. If a release fails, point users at the prior working Git revision and publish a corrected version after rerunning checks.
