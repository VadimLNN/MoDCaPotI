"""Read-only source availability check, including the GitHub-hosted runner context."""
import json
import os
import platform
from pathlib import Path

from main import ROOT, collect_sources, configuration
from processing.normalization import utcnow
from storage import save


def main():
    sources, aliases, filters = configuration()
    for key,config in sources.items():
        if not isinstance(config,dict):continue
        if 'pages' in config:config['pages']=1
        if 'max_details' in config:config['max_details']=1
        if 'per_page' in config:config['per_page']=min(config['per_page'],10)
        if 'queries' in config:config['queries']=config['queries'][:1]
    results=collect_sources(sources,aliases,filters)
    report=dict(checked_at=utcnow(),environment='github-actions' if os.getenv('GITHUB_ACTIONS') else 'local',
                runner_os=os.getenv('RUNNER_OS',platform.system()),run_id=os.getenv('GITHUB_RUN_ID'),
                revision=os.getenv('GITHUB_SHA'),sources=[status for rows,status in results])
    report['sources'].append(dict(source='GetMatch',status='disabled',received=0,unique_received=0,seconds=0,
                                  errors=[sources['getmatch']['reason']]))
    save(ROOT/'reports/source-access.json',report)
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0


if __name__=='__main__':raise SystemExit(main())
