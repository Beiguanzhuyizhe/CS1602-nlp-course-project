"""Score only independently supplied human labels; missing labels stay missing."""
import argparse
from .core import read,write
from pathlib import Path

def score(audit,review,out):
    root=Path(audit);gold=read(review)
    if not gold.get('reviewer') or not gold.get('reviewed_at'):raise ValueError('reviewer/time required')
    labels=gold['records'];sample=read(root/'review30.json');genres=read(root/'genre_review.json')
    covered=[r for r in sample if labels.get(r['context_id'],{}).get('section_gold') in ('intro','background','method','experiment','discussion','unknown')]
    correct=sum(labels[r['context_id']]['section_gold']==r['section_kind'] for r in covered)
    located=[r for r in sample if all(labels.get(r['context_id'],{}).get(k) in ('yes','no') for k in ('location_correct','attribution_correct'))]
    location_ok=sum(all(labels[r['context_id']][k]=='yes' for k in ('location_correct','attribution_correct')) for r in located)
    genre_gold=[r for r in genres if labels.get(r['work_id'],{}).get('survey_gold') in ('yes','no')]
    tp=sum(r['genre_hint']=='survey' and labels[r['work_id']]['survey_gold']=='yes' for r in genre_gold)
    fp=sum(r['genre_hint']=='survey' and labels[r['work_id']]['survey_gold']=='no' for r in genre_gold)
    fn=sum(r['genre_hint']!='survey' and labels[r['work_id']]['survey_gold']=='yes' for r in genre_gold)
    result=dict(section_reviewed=len(covered),section_correct=correct,location_reviewed=len(located),location_correct=location_ok,
        genre_papers_total=len(genres),genre_reviewed=len(genre_gold),tp=tp,fp=fp,fn=fn,
        genre_precision=tp/(tp+fp) if tp+fp else None,
        section_sampling_passed=len(covered)==30 and correct>=27,
        location_sampling_passed=len(located)==30 and location_ok>=28,
        genre_passed=len(genre_gold)==len(genres) and fn==0 and tp>0 and tp/(tp+fp)>=.9)
    write(out,result);print(result)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--audit',required=True);p.add_argument('--review',required=True);p.add_argument('--out',required=True)
    a=p.parse_args();score(a.audit,a.review,a.out)
