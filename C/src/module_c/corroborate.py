"""Optional, explicitly sourced identity supplements. Never change raw automatic decisions."""
from urllib.parse import urlsplit
import re
from lxml import html
from .scholar import compact, first_page


def mailbox_in_paper(text, address):
    """Recognize an institutional email printed alone or in a grouped address."""
    text=' '.join(text.casefold().split())
    user,sep,domain=address.casefold().partition('@')
    if not sep or not user or not domain:
        return False
    if re.search(r'(?<![\w.+-])'+re.escape(address.casefold())+r'(?![\w.-])',text):
        return True
    for group in re.findall(r'\{([^{}]{1,400})\}@'+re.escape(domain)+r'(?![\w.-])',text):
        if user in {p.strip() for p in group.split(',')}:
            return True
    return False


def validate_record(entry,person,paper,work,profile,award):
    """All cross-language aliases and transcribed list entries require disclosed sources."""
    name=entry['name_local']
    institution=entry['institution']
    address=entry['mailbox']
    email_domain=address.partition('@')[2]
    if not email_domain or not (urlsplit(entry['profile']).hostname or '').endswith('.'+email_domain):
        return 'profile_domain_mismatch'
    if (not name or name not in profile or address.casefold() not in profile.casefold()
            or not mailbox_in_paper(paper,address)):
        return 'unverified_email_link'
    if compact(person['name']) not in compact(paper[:1000]):
        return 'no_byline'
    if (not institution or entry['institution_en'] not in person['affiliations']
            or entry['institution_en'].lower() not in paper.lower()):
        return 'unverified_affiliation'
    if compact(address.split('@')[0]) not in {compact(person['name']),compact(''.join(reversed(person['name'].split())))}:
        return 'name_mismatch'
    if (not entry['title'] or not str(entry['year']) in award or entry['title'] not in award
            or not re.search(re.escape(name)+r'\s*'+re.escape(institution),award)):
        return 'award_unmatched'
    if not work.get('year') or not entry.get('year'):
        return 'unknown_time'
    return 'after_publication' if entry['year']>work['year'] else 'same_year' if entry['year']==work['year'] else 'before_publication'


def source_text(blob):
    tree=html.fromstring(blob.decode('utf-8',errors='replace'))
    for el in tree.xpath('//script|//style|//noscript'):
        el.drop_tree()
    return ' '.join(' '.join(tree.itertext()).split())


def corroborate(entries,people,app):
    out=[]
    for entry in entries:
        result={'entry':entry,'status':'unresolved','source_mode':'reviewed_sources'}
        out.append(result)
        matches=[p for p in people if p['id']==entry['author_id'] and p['work']==entry['work']]
        if len(matches)!=1:
            result['reason']='missing_unique_author'
            continue
        person=matches[0]
        try:
            profile,raw=app.s.fetch(entry['profile'],'identity')
            if profile['status']!=200:
                raise LookupError('profile_unavailable')
            result['profile_source']=profile
            official,listing=app.s.fetch(entry['announcement'],'identity')
            award=source_text(listing) if official['status']==200 else ''
            result['announcement_source']=official
            if entry['name_local'] not in award:
                award=entry.get('reviewed_excerpt','')
                result['source_mode']='reviewed_excerpt'
            page=first_page(app.docs[person['document']],app.package)
            when=validate_record(entry,person,page,app.works[person['work']],source_text(raw),award)
            if when in ('after_publication','before_publication','same_year'):
                result.update(status='corroborated',timing=when,paper_year=app.works[person['work']]['year'],
                              document_id=person['document'],page=1)
            else:
                result['reason']=when
        except (ValueError,KeyError,LookupError,OSError) as e:
            result['reason']=type(e).__name__
    return out
