"""Local reproducible B -> C check; not the final D runner or a semantic benchmark."""
import argparse
import hashlib
import json
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'B/src'), str(ROOT/'C/src')]
from module_b.core import run, read, write, records
from module_b.validation import validate
from module_b.tools import execute_tool
from module_c.__main__ import main as c_main


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument('--a-handoff', type=Path, required=True)
    cli.add_argument('--config', type=Path, required=True)
    cli.add_argument('--out', type=Path, required=True)
    args = cli.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    original = ROOT/'A/runs/lin_zhouhan_final/raw/handoff.json'
    baseline, latest = args.out/'baseline_b', args.out/'b_offline'
    # All PDFs and parser outputs must already be cached by the online B run.
    with patch('requests.get', side_effect=AssertionError('offline GET forbidden')), \
         patch('requests.post', side_effect=AssertionError('offline POST forbidden')):
        baseline_code = run(original, args.config, baseline, True)
        b_code = run(args.a_handoff, args.config, latest, True)
        for a, b in ((original, baseline), (args.a_handoff, latest)):
            errors = validate(a, b)
            if errors:
                raise ValueError(errors)
        c0 = args.out/'c0'
        config = ROOT/'C/configs/default.json'
        common = ['--a-handoff', str(args.a_handoff), '--config', str(config), '--offline']
        c_code = c_main(['run', *common, '--b-package', str(latest), '--out', str(c0)])
        if c_code not in (0, 2):
            raise ValueError('C initial run failed')
        requests = records(c0, 'decision_requests')
        request = next((r for r in requests if r['action']=='expand_context'), None)
        c_latest = c0
        tool_code = None
        if request:
            req = args.out/'request.json'; write(req, request)
            expanded = args.out/'b_expanded'
            tool_code = execute_tool(req, args.a_handoff, latest, expanded, True)
            result = read(expanded/'tool_result.json')
            result['output_package_path'] = 'b_expanded'
            results = args.out/'results.jsonl'
            results.write_text(json.dumps(result)+'\n', encoding='utf-8')
            c_latest = args.out/'c1'
            c_code = c_main(['resume', *common, '--b-package', str(expanded),
                            '--previous-package', str(c0), '--tool-results', str(results),
                            '--out', str(c_latest)])
            if c_code not in (0, 2):
                raise ValueError('C resume failed')
            latest = expanded
        validated = c_main(['validate', '--a-handoff', str(args.a_handoff),
                            '--b-package', str(latest), '--package', str(c_latest)])
        if validated:
            raise ValueError('C validation failed')
    summary = dict(a_input_sha256=hashlib.sha256(args.a_handoff.read_bytes()).hexdigest(),
        baseline_code=baseline_code, b_code=b_code, c_code=c_code, tool_code=tool_code,
        zero_requests_get_post=True, semantic_accuracy=None,
        baseline_b=read(baseline/'raw/coverage.json'),
        enriched_b=read(args.out/'b_offline/raw/coverage.json'),
        c_initial=read(c0/'raw/coverage.json'), c_after_one_action=read(c_latest/'raw/coverage.json'))
    write(args.out/'summary.json', summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__=='__main__':
    main()
