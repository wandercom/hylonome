"""Separate process gives the whole site audit a hard wall-clock bound."""
import json
from pathlib import Path
import sys
from ..checks.grouping import share_site_observations, site_grouping
from ..storage import read_json
from .browser import inspect
from .first_view import summarize


def main():
    try:
        job = read_json(Path(sys.argv[1]))
        with site_grouping() as splits:
            findings, summary = inspect(job['document'], job['vocabulary'], job['pages'], job['output'],
                                        job['widths'], job['javascript'], job['preview'])
        findings = summarize(findings, summary)
        share_site_observations(findings, summary, splits)
        print(json.dumps({'findings': findings, 'summary': summary}, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({'error': str(exc)}))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
