"""Offline SQLite search scale test. Never imports the corpus packages."""
import hashlib
import json
import math
import random
import resource
import sqlite3
import sys
import tempfile
import time
from importlib.metadata import distribution
from pathlib import Path

from prose import GraphStore, parse, search_prose

PACKAGES = ['httpx','fastapi','pydantic','openpyxl','reportlab','pypdf','fonttools',
            'matplotlib','pandas','numpy','scipy','sympy']


def sources():
    for project in PACKAGES:
        dist = distribution(project)
        for f in sorted(dist.files or [], key=str):
            if f.suffix != '.py' or {'tests', 'test', '..'} & set(f.parts):
                continue
            yield str(f), f.locate().read_text(encoding='utf8')


def percentiles(values):
    ordered = sorted(values)
    return {f'p{p}': round(ordered[math.ceil(len(values)*p/100)-1], 3)
            for p in (50, 95, 99)}


def run():
    report = {'python': sys.version.split()[0], 'sqlite': sqlite3.sqlite_version,
              'packages': {p: distribution(p).version for p in PACKAGES}, 'results': []}
    stream = sources()
    skipped = []
    files = {}
    prompts = {}
    total = 0
    rng = random.Random(209)
    digest = hashlib.sha256()
    with tempfile.TemporaryDirectory() as directory, GraphStore(Path(directory)/'index.db') as store:
        duration = 0.0
        for threshold in [100000,500000,1000000]:
            start = time.perf_counter()
            while total < threshold:
                path, content = next(stream)
                try:
                    result, questions = parse(path, content)
                except (SyntaxError, ValueError):
                    skipped.append(path)
                    continue
                if path in files:
                    raise ValueError(path)
                digest.update((path + result.file_info.content_hash).encode())
                files[path] = content
                store.upsert_parse_result(result)
                prompts.update(questions)
                total += len(content.splitlines())
            duration += time.perf_counter() - start
            queries = rng.sample(sorted(prompts), 200)
            latencies = []
            ranks = []
            for target in queries:
                t = time.perf_counter()
                hits = search_prose(store, prompts[target], limit=10)
                latencies.append(1000*(time.perf_counter()-t))
                ranks.append(next((i for i,h in enumerate(hits,1) if h.id == target),0))
            changes = []
            for i,path in enumerate(rng.sample(sorted(files), 30)):
                marker = f'zzscaleprobe{i}'
                t = time.perf_counter()
                changed,_ = parse(path, files[path] + f'\n\ndef {marker}(): pass\n')
                store.upsert_parse_result(changed)
                changes.append(1000*(time.perf_counter()-t))
                assert [h.name for h in store.search(marker)] == [marker]
                store.upsert_parse_result(parse(path,files[path])[0])
                assert not store.search(marker)
            report['results'].append(dict(lines=total, files=len(files), skipped=len(skipped),
                corpus_sha256=digest.hexdigest(), symbols=store.get_stats()['symbols'],
                parse_and_index_s=round(duration,3), lookup_ms=percentiles(latencies),
                single_file_ms=percentiles(changes), restored=len(changes),queries=len(queries),
                top1=ranks.count(1),top10=sum(bool(r) for r in ranks),
                peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))
    report['skipped'] = skipped
    return report


if __name__ == '__main__':
    print(json.dumps(run(),indent=2))
