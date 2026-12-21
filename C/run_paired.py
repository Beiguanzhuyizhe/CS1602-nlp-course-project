"""Replay the public phase3 arms with a pinned model. Network access is opt-in."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

from compare_occurrences import compare

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'D'))
from investigate import Investigation, select
from services import Services, key, load, save
from module_c.occurrences import packets


def public_contexts(bundle):
    # The handoff includes paper text. Reject additions, including licensed supplements.
    digest = hashlib.sha256()
    for path in sorted((bundle/'b').rglob('*'), key=lambda p: p.relative_to(bundle).parts):
        if path.is_file() and not path.name.startswith('.'):
            if path.is_symlink():
                raise ValueError('unexpected symlink')
            digest.update(path.relative_to(bundle).as_posix().encode() + b'\0' + hashlib.sha256(path.read_bytes()).digest())
    active = bundle/'active.json'
    if (digest.hexdigest() != '773ce43c50537a322318a587e0967bf24ba8a961e9d49e9fd15ccb4c92a7581b'
            or hashlib.sha256(active.read_bytes()).hexdigest() != 'fa267be826b1754832621da5b6de115e7a54a079275901d3dbeddeedab735292'):
        raise ValueError('expected unmodified public phase3 inputs')
    contexts = select(bundle/'b', active)
    hints = packets(contexts)
    allowed = {(c['quote'], c['callout']['marker']) for c in contexts if c['context_id'] in hints}
    if len(contexts) != 63 or len(allowed) != 29:
        raise ValueError('unexpected sample')
    return contexts, allowed


class PairedServices(Services):
    """Share the frozen profiles, singletons and vectors. Only the 29 positions can call a model."""
    def __init__(self, cache, channels, limits, allowed, requested):
        super().__init__(cache, channels, limits)
        self.frozen = Services(cache, [])
        self.allowed, self.requested = allowed, requested

    def inference(self, vector, payload):
        if vector:
            return self.frozen.inference(True, payload)
        data = json.loads(payload['messages'][1]['content'])
        if isinstance(data, dict) and (data.get('context'), data.get('marker')) in self.allowed:
            return super().inference(False, dict(payload, model=self.requested))
        fingerprint = key(['https://api.deepseek.com/chat/completions', payload])
        receipt, raw = self.frozen.call('model', fingerprint, None)
        return json.loads(raw), receipt

    def call(self, service, fingerprint, action, reserve=0, refresh=False):
        if service != 'model' or action is None:
            return super().call(service, fingerprint, action, reserve, refresh)

        def record_route():
            meta, data = action()
            return dict(meta, model='deepseek-v4-flash', requested_id=meta['model'],
                        returned_id=json.loads(data).get('model')), data
        return super().call(service, fingerprint, record_route, reserve, refresh)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=Path)
    parser.add_argument('root', type=Path)
    parser.add_argument('--cache', type=Path, required=True, help='copy of phase3/cache')
    parser.add_argument('--model-id', required=True, help='pinned request ID supported by your endpoint')
    parser.add_argument('--enable-model', action='store_true', help='allow paid model calls on cache misses')
    args = parser.parse_args()
    if not args.cache.is_dir() or any(p.resolve().is_relative_to(args.bundle.resolve()) for p in (args.cache, args.root)):
        parser.error('use a cache copy and a fresh output outside the bundle')
    contexts, allowed = public_contexts(args.bundle)
    os.environ.update(DEEPSEEK_MODEL='deepseek-v4-flash', EMBEDDING_MODEL='BAAI/bge-m3',
                      EMBEDDING_BASE_URL='https://api.siliconflow.cn/v1')
    args.root.mkdir(parents=True)
    used = Services(args.cache, []).used
    limits = load(args.bundle/'limits.json')
    for name, extra in [('model', 128), ('tokens', 600000)]:
        limits[name] = min(limits[name], used[name] + extra)
    for mode in ('local', 'model'):
        root = args.root/mode
        service = PairedServices(args.cache, ['model'] if args.enable_model else [], limits, allowed, args.model_id)
        app = Investigation(args.bundle/'b', root, service)
        app.flags['paper_context'] = mode
        save(root/'experimental.json', app.flags)
        save(root/'settings.json', dict(flags=app.flags, depth=app.depth, requested_id=args.model_id))
        app.init()
        rows = app.judge(contexts)
        if any(not row.get('source_quotes') and row['stop_reason'] != 'link_conflict' for row in rows):
            raise SystemExit(f'Incomplete {mode} arm. Check cache, endpoint and limits before continuing.')
    compare(args.bundle, args.root/'model', args.cache, args.root/'local')


if __name__ == '__main__':
    main()
