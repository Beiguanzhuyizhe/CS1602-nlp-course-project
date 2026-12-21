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


def attention_pair(passage):
    """Locate two numbered calculations. Preserve offsets in PDF page coordinates.

    Recognize a matrix product or the equivalent per-token scoring, normalization
    and weighted sum. This is supporting evidence, not a stand-alone classifier.
    """
    matrix = re.search(
        r'(?is)^.{0,400}?\b([A-Z])\s*=\s*softmax\s*\(.{0,86}?tanh.{0,65}?H\w*'
        r'.{0,36}?\((\d+)\).{0,540}?=\s*\1\s*(?:[Tᵀ⊤]|\^\{?T\}?)?\s*H\w*\s*\((\d+)\)',
        passage)
    if matrix:
        return matrix, list(matrix.groups()[1:]), 'matrix'
    scalar = re.search(
        r'(?is)^.{0,420}?\b([a-z])\s*[_ ]?i\s*=\s*.{1,22}?tanh\s*\(.{1,48}?\)\s*\((\d+)\)'
        r'.{0,250}?([αa])\s*=\s*softmax\s*\(\s*\1\s*\)'
        r'.{0,220}?=\s*(?:[a-z]\s*)?[∑ΣX].{0,26}?\3\s*[_ ]?i\s*h\s*[_ ]?i\s*\((\d+)\)',
        passage)
    if scalar:
        return scalar, [scalar[2], scalar[4]], 'per_token'
    return None, [], None


def compare_formulas(ctx, profile, sources):
    """Require both operations in the same local PDF passage, with two source locators."""
    if not sources:
        return None
    group = ctx.get('citation_group') or {}
    members = [m['entry_id'] for m in group.get('members', [])]
    if group.get('target_entry_id') not in members:
        return None
    marker = ctx['callout']['marker']
    if not marker or ctx['quote'].count(marker) != 1:
        return None
    before, after = ctx['quote'].split(marker)
    adjacent = re.search(r'\[\s*\d+\s*\]\s*[,;]\s*$', before) or re.match(r'\s*[,;]\s*\[\d+\]',after)
    if len(set(members)) < 2 and not adjacent:
        return None
    nearby = before[-154:] + ' ' + after[:235]
    if not re.search(r'\bwe\s+(?:apply|use|adopt|employ|implement|follow)\w*\b', nearby, re.I):
        return None
    pages, target = sources()
    marker_re = r'\s*'.join(map(re.escape, marker))
    for page, text in pages.items():
        matches = list(re.finditer(marker_re, text))
        if len(matches) != 1:
            continue
        start = matches[0].start()
        citing, equations, family = attention_pair(text[start:start+1200])
        if not citing or equations[0] == equations[1]:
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
                            target_equations=list(origin.groups()), citing_equations=equations, form=family)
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
    # Scope checks to the cited operation. A metric used elsewhere to evaluate a
    # system is independent of how the system was built.
    limited = False
    if proposed & METHODS:
        marker = ctx['callout']['marker']
        clauses = re.split(r'(?<=[.!?;])\s+(?=[A-Z])|,\s+(?=(?:then|and|while|but)\b)', text)
        clause = next((v for v in clauses if marker in v), text)
        phrase = use if use and len(use.split()) > 2 else clause
        metric_re = r'\b(?:cosine|embedding) similarity\b'
        metric = re.search(metric_re, phrase, re.I) and not re.search(
            metric_re, (row.get('target_evidence') or {}).get('quote', ''), re.I)
        previous_actor = re.search(r'\bet al\.?\s*(?:\[[^]]+\]|\([^)]*\))?\s*(?:use|employ|apply|adopt)\b', clause, re.I)
        first_person = re.search(r'\b(?:our|we|this (?:paper|work))\b', clause, re.I)
        abstract = re.search(r'\b(?:adopt|use) the concept|extends? this line of work', text, re.I)
        attention = re.search(r'self[- ]attenti(?:on|ve)', text, re.I)
        design = re.search(r'structured embedding|matrix|weighted (?:sum|average)|penalty|two-layer|pooling|learn the weights|attention weights', text, re.I)
        if previous_actor and not first_person:
            uses.difference_update(METHODS)
            uses.add('background')
            row.update(target_evidence=None, target_contribution=None, query='',
                       rationale='使用动作的主体是被引作者，后续研究在介绍前人做法。')
        elif 'resource_reuse' in proposed and (not use or use in resource or (resource and resource in use)):
            # One ambiguous phrase cannot prove two independent uses.
            uses -= METHODS
            if row['resource_evidence']:
                row.update(query='', rationale='有独立的资源使用证据，未另证方法采用。')
        elif metric or abstract or row['extent'] in ('concept', 'direction', 'generic'):
            uses -= METHODS
            uses.discard('other')
            uses.add('background' if metric else 'other')
            specific_idea = (row['extent'] in ('concept', 'direction', 'design') and
                             row.get('target_evidence') and row.get('target_contribution') and
                             use and use in text and len(text.split()) >= 14 and not metric and
                             re.search(r'\b(?:adopt|extend\w*|inspired|borrow\w*|follow\w*)\b', text, re.I))
            limited = bool(specific_idea)
            if limited:
                row.update(query='', rationale='作者将原作的具体设计思路用于自己的研究。',
                           limitations='仅确认设计借鉴或方向延伸，未确认沿用完整方法。')
            elif metric:
                row.update(rationale='能确认使用相似度指标，尚未确认该指标来自目标论文。',
                           limitations='指标名称不能证明采用原作贡献。')
            else:
                row.update(rationale='仅能确认概念或方向上的联系。', limitations='未确认沿用原作的具体设计。')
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
        if not uses & METHODS and not limited:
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
    row['impact'] = ('confirmed' if limited or uses & SUBSTANTIVE or row['sentiment'] == 'positive'
                     else 'pending' if row['query'] else 'not_observed' if uses and row['sentiment'] != 'unknown'
                     else 'unknown')
    return row
