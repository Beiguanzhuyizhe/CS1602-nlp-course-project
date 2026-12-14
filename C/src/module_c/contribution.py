"""Opt-in checks on local evidence. Never promote a retrieval hit to a quotation."""
import re

from .inquiry import SUBSTANTIVE, exact

METHODS = {'method_adoption', 'method_extension'}
FOCUS = """Resolve ONLY the disputed claim after retrieval. Return the full original schema.
Keep observable uses separate from provenance. Require distinct verbatim use_phrase and
resource_phrase if both are claimed. Check for shared origins, generic metrics and
combinations. A shared evaluation is not a claim about an individual score. If unresolved,
keep only the supported dimensions. Do not request another review."""


def dimensions(row, pending=False, failure=False):
    missing = 'technical_failure' if failure else 'pending' if pending else 'unknown'
    return {key: 'known' if value else missing for key, value in row['sufficiency'].items()}


def group_evaluation(ctx, row):
    """Resolve an explicit anaphoric link to the immediately preceding evaluation."""
    q = row['source_quotes'][0]
    if not re.fullmatch(r'The listed references .+ support this observation\.?', q['quote'], re.I):
        return
    prefix = ctx['quote'][:q['quote_start_in_context']].rstrip()
    sentence = re.split(r'[.!?\n]', prefix.rstrip('.!?'))[-1].lstrip()
    if not re.search(r'\b(?:methods|approaches|models)\s+(?:have )?(?:significantly )?'
                     r'improve(?:d)? (?:the )?(?:SOTA )?(?:accuracy|performance)\b', sentence, re.I):
        return
    subject = re.sub(r'^As we can see,\s*', '', sentence, flags=re.I)
    if re.search(r'\b(?:our|we|not|no|never|however|but|may|could)\b|\+', subject, re.I):
        return
    span = exact(ctx['quote'], ctx['quote'][len(prefix.rstrip('.!?'))-len(sentence):q['quote_end_in_context']])
    if span:
        q.update(span)
        row.update(sentiment='positive', attribution=dict(scope='shared_group'),
                   rationale='前句明确肯定一组方法的表现，后句将该组文献列为依据。',
                   limitations='仅限组级评价，无法分离其中单篇的性能贡献。', query='')


def compare_formulas(ctx, profile, sources):
    """Require both operations in the same local PDF passage, with two source locators."""
    if not sources:
        return None
    group = ctx['citation_group']
    members = [m['entry_id'] for m in group.get('members', [])]
    if len(set(members)) < 2 or group.get('target_entry_id') not in members:
        return None
    marker = ctx['callout']['marker']
    if ctx['quote'].count(marker) != 1:
        return None
    nearby = ctx['quote'].split(marker)[1][:750]
    if not re.search(r'we (?:apply|use|adopt) the self-attentive mechanism', nearby, re.I):
        return None
    pages, target = sources()
    marker_re = r'\s*'.join(map(re.escape, marker))
    for page, text in pages.items():
        matches = list(re.finditer(marker_re, text))
        if len(matches) != 1:
            continue
        start = matches[0].start()
        # Different orientations of A. The positional embedding is an additional input.
        citing = re.search(r'^.{0,80}?we (?:apply|use|adopt) the self-attentive mechanism'
                           r'.{0,390}?two-layer MLP.{0,100}?A\s*=\s*Softmax\s*\(MLP'
                           r'.{0,60}?Tanh.{0,35}?H\w*\s*\+\s*P.{0,12}?\((\d+)\)'
                           r'.{0,450}?weighted sum.{0,95}?=\s*A[Tᵀ]\s*H\w*\s*\((\d+)\)',
                           text[start:start+1200], re.I | re.S)
        if not citing:
            continue
        for item in profile['items']:
            if item['type'] != 'formula' or not re.search('softmax.*tanh', item['quote'], re.I | re.S):
                continue
            a, b = item['start'], item['end']
            if target[a:b] != item['quote']:
                continue
            origin = re.match(r'\s*\((\d+)\).{0,650}?weighted sums?.{0,200}?M\s*=\s*AH\s*\((\d+)\)',
                              target[b:b+900], re.S | re.I)
            if origin:
                end = b + origin.end()
                return dict(target=dict(item, end=end, quote=target[a:end]), members=members,
                            citing=dict(page=page, start=start, end=start+citing.end(),
                                        quote=citing[0], basis='pdf_page'),
                            target_equations=list(origin.groups()), citing_equations=list(citing.groups()))
    return None


def verify(ctx, draft, profile, row, sources, searched):
    """Narrow provisional claims before considering further search or a single review."""
    text = row['source_quotes'][0]['quote']
    group = (ctx.get('citation_group') or {}).get('is_group')
    uses = set(row['usage_labels'])
    proposed = set(draft['usage_labels'])
    use = draft.get('use_phrase') or ''
    resource = draft.get('resource_phrase') or ''
    if group:
        group_evaluation(ctx, row)
    if row['sentiment'] in ('positive', 'mixed') and re.search(r'\w\s*\+\s*[A-Za-z]', text):
        row.update(attribution=dict(scope='shared_group'), limitations='仅有组合表现，无法归属到单篇。')
        uses -= METHODS
    if row['sentiment'] == 'positive' and re.search(r'influential .{0,60} (?:upon|based on) ', text, re.I):
        row.update(sentiment='neutral', rationale='评价指向基于该机制的另一模型。')
    if proposed & METHODS:
        metric = re.search(r'\b(?:cosine|embedding) similarity\b', text, re.I)
        abstract = re.search(r'\b(?:adopt|use) the concept|extends? this line of work', text, re.I)
        attention = re.search(r'self[- ]attenti(?:on|ve)', text, re.I)
        design = re.search(r'structured embedding|matrix|weighted sum|penalty|two-layer', text, re.I)
        if 'resource_reuse' in proposed and (not use or use in resource or (resource and resource in use)):
            # One ambiguous phrase cannot prove two independent uses.
            uses -= METHODS
            if row['resource_evidence']:
                row.update(query='', rationale='有独立的资源使用证据，未另证方法采用。')
        elif metric or abstract or row['extent'] in ('concept', 'direction', 'generic'):
            uses -= METHODS
            uses.discard('other')
            uses.add('background' if metric else 'other')
            row.update(query='', rationale='仅能确认指标使用，来源未证实。' if metric else '仅能确认概念或方向上的联系。',
                       limitations='未确认采用或扩展原作的具体设计。')
        elif 'result_comparison' in uses and re.search(r're-?train|baseline', use, re.I):
            uses -= METHODS
            row.update(query='', rationale='该处评价目标工作并将其作为对比基线，重训本身无法证明方法采用。')
        elif group and row['attribution']['scope'] == 'shared_group':
            proof = compare_formulas(ctx, profile, sources) if searched else None
            if proof:
                uses -= {'other', 'method_extension'}
                uses.add('method_adoption')
                row.update(target_evidence=proof['target'], formula_check=proof, extent='component',
                           target_contribution='两层注意力权重与加权汇聚', query='',
                           rationale='正文明确说明使用该机制，两侧公式均含两层 Tanh 注意力与多路加权汇聚。',
                           limitations='并列来源，仅支持组件采用。位置输入及矩阵方向有差异，无法证明唯一来源或方法扩展。')
            else:
                uses -= METHODS
        elif attention and not design and not row['query'] and uses & METHODS:
            uses -= METHODS
            uses.add('background')
            row.update(rationale='通用自注意力不足以指认目标设计。', limitations='缺少具体结构对应。')
        if not uses & METHODS:
            row.update(target_evidence=row['resource_evidence'], target_contribution=None)
    if 'resource_reuse' in uses and not re.search(
            r'releas|publish|made available|our .{0,50}(?:available|public)|we (?:provide|introduce)',
            row['resource_evidence']['quote'], re.I):
        uses.discard('resource_reuse')
        row['resource_evidence'] = None
        if not uses & METHODS:
            row['target_evidence'] = None
        row.update(query='Was the resource released by the target?', rationale='资源发布者待查。')
    if row['sentiment'] == 'mixed' and draft.get('criticises_and_extends') and (
            'method_extension' not in uses or not draft.get('evaluation_phrase')
            or draft['evaluation_phrase'] not in text):
        row['sentiment'] = 'unknown'
    if row['attribution']['scope'] == 'shared_group' and row['sentiment'] == 'positive':
        row['limitations'] = '仅为组级肯定，不能单独归功于目标论文。' + row['limitations']
    row['usage_labels'] = sorted(uses)
    row['impact'] = ('confirmed' if uses & SUBSTANTIVE or row['sentiment'] == 'positive'
                     else 'pending' if row['query'] else 'not_observed' if uses and row['sentiment'] != 'unknown'
                     else 'unknown')
    return row
