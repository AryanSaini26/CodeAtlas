# First field trial

Start with ten Python developers who have a failing pytest case or regularly triage CI. Recruit from projects where you already have a working relationship, colleagues who maintain Python services, or a university programming group. Ask privately for permission before sharing a link. Avoid unrelated pull request threads.

## The question

When a traceback points inside a dependency, does seeing a second lead and a related test help someone find the first useful file faster?

1. Ask for a recent public failure they can reproduce. Use the failing commit. Accept a private local trial without requesting its source or logs.
2. Observe whether they can start without help. Record setup failures. For a comparison, use two unfamiliar tasks of similar length and alternate which tool goes first. Give the usual workflow its normal editor, agent, or repeated searches.
3. Record time to the first useful file, whether the person opened it, whether a suggested test was relevant, and whether they abandoned the task. Ask what they would have opened next. Report incomplete sessions separately.
4. Check back after seven days for a second, different bug they chose to investigate. Keep only consented aggregate results. Count distinct developers separately from benchmark runs or site visits.

Decide ahead of time. If three of ten independently use it again and two bring another real failure, improve their most common friction. If setup blocks them, fix setup and repeat. If people finish setup but consistently prefer their existing workflow, pause development and interview them about the next step that still hurts.

## First run on a past failure

```sh
stratum investigate --file failure.txt --fixed-by HEAD --json
```

Use the original report and the single commit that fixed it. The command ranks the parent revision before checking the diff. It prints no source, filenames or commit IDs on success. A hit means one suggested file changed. A null rank on an eligible fix counts as a miss.

## Alternatives worth comparing

- [errd](https://pypi.org/project/errd/) and [PatchPacket](https://github.com/CHAPAPOPA/patchpacket) are close alternatives for building debugging context. [pytest-diagnose](https://github.com/tescalada/pytest-diagnose) records structured test failures. Ask whether a competing lead and an independent check against the eventual fix would change the next file someone opens.

- [Graphify](https://github.com/Graphify-Labs/graphify), [GitNexus](https://github.com/nxpatterns/gitnexus) and [CodeGraphContext](https://github.com/CodeGraphContext/CodeGraphContext) already cover repository graphs and navigation. Compare the first useful edit location after starting from a failure.
- [Serena](https://github.com/oraios/serena) can resolve symbol references. Treat spelling-based caller hints as approximate.
- [Agentless](https://github.com/OpenAutoCoder/Agentless) and [LocAgent](https://github.com/gersteinlab/LocAgent) tackle localization. Keep model, requests, tool time and cost separate from retrieval-only results.
- Include the last local path and the editor's usual search. Test a clean checkout and a warm index separately. Keep the same revision and file cap and hide the solution until scoring.

For a wider release, follow the [Show HN guidelines](https://news.ycombinator.com/showhn.html) and let readers try the working tool immediately. Record one case it loses as well as one it wins. For an [MCP registry listing](https://modelcontextprotocol.io/registry/quickstart), first verify ownership of the published distribution and namespace. A listing is one way to reach a tester. It does not establish repeated use.
