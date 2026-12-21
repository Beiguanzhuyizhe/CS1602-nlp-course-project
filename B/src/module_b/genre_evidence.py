"""Auditable document-type hints with exact title/abstract quotes, not human gold."""
import re
from lxml import etree as ET
import pymupdf


def extract_abstract(package,doc):
    ns={'t':'http://www.tei-c.org/ns/1.0'}
    root=ET.parse(str(package/doc['structured_path']),ET.XMLParser(resolve_entities=False,no_network=True))
    nodes=root.xpath('//t:teiHeader//t:abstract',namespaces=ns)
    abstract=' '.join(' '.join(''.join(n.itertext()).split()) for n in nodes)
    if doc['media_type']=='application/xml':
        root=ET.parse(str(package/doc['file_path']),ET.XMLParser(resolve_entities=False,no_network=True))
        nodes=root.xpath('//*[local-name()="front"]//*[local-name()="abstract"]')
        return ' '.join(' '.join(''.join(n.itertext()).split()) for n in nodes),'source_xml_abstract'
    with pymupdf.open(package/doc['file_path']) as pdf:
        first='\n'.join(pdf[i].get_text() for i in range(min(2,len(pdf))))
    return abstract+'\n\n'+first,'tei_header_abstract_and_pdf_first_two_pages' if abstract else 'pdf_first_two_pages'


# Surveys of people collect primary data. Only a survey of the literature
# carries the review prior. Look at the object of the verb before assigning it.
_POPULATION = re.compile(
    r"(?i)\bsurvey(?:\s+of|\s+among|\s+with|\s+involving)?\s+(?:over |about |nearly |more than )?"
    r"(?:[\d,]+\s+)?(?:[\w-]+\s+){0,3}?"
    r"(?:participants?|respondents?|patients?|practitioners?|workers?|employees?|"
    r"visitors?|households?|users?|students?|developers?|volunteers?|adults?)\b"
)
_SCHOLARLY = re.compile(r"(?i)\b(?:works?|studies|approaches|methods|literature|papers|publications|algorithms)\b")


def _questionnaire(text):
    subject = _POPULATION.search(text)
    return bool(subject and not _SCHOLARLY.search(subject[0]))


def identify(title,abstract,headings):
    signals=[]
    # Survey assertions must describe this paper, not a cited paper or a customer review.
    title_survey=re.search(r'(?i)\b(?:a survey|a review|systematic review|survey on|survey of)\b',title)
    abstract_survey=re.search(r'(?i)(?:this (?:paper|survey|review)\s+(?:provides?|presents?|reviews?|surveys?|offers?)|we\s+(?:provide|present|conduct))[^.]{0,100}\b(?:review|survey|taxonomy)\b',abstract)
    # A colon subtitle alone is ambiguous (e.g. a survey of people). Require
    # the abstract to explicitly describe a review of published work as well.
    if (re.search(r'(?i):\s*survey\b', title) and
            re.search(r'(?i)\bsurvey of (?:recent |existing |previous )?(?:work|studies|approaches|methods|literature)', abstract.split('\n\n',1)[0])):
        title_survey=True
    if title_survey and _questionnaire(title):
        title_survey=None
    if abstract_survey:
        sentence=abstract[abstract_survey.start():].split('.',1)[0]
        if _questionnaire(sentence):
            abstract_survey=None
    if title_survey:signals.append(dict(source='title',quote=title))
    if abstract_survey:signals.append(dict(source='abstract',quote=abstract_survey[0]))
    overview_scope=re.search(r'(?i)\b(?:we review|comprehensive review|systematic review|this survey|review paper|review article)\b',abstract)
    if overview_scope:signals.append(dict(source='abstract',quote=abstract[max(0,overview_scope.start()-60):overview_scope.end()+160]))
    review_scope=re.findall(r'(?i)(?:we (?:also )?present the main architectures|we then examine recent trends|we classify them according|technical and ethical issues)',abstract)
    if len(review_scope)>=3:
        signals.extend(dict(source='abstract',quote=s) for s in review_scope)
    research=re.search(r'(?i)\b(?:we (?:propose|introduce|develop|conduct|evaluate|prove|present|build|employed)|this (?:paper|work|study) (?:proposes|introduces|presents|develops)|we developed|this research pioneers)\b[^.]{0,230}',abstract)
    if research and re.match(r'(?i)we propose a discussion',research[0]):research=None
    if research:signals.append(dict(source='abstract',quote=research[0]))
    broad_organization=sum(bool(re.search(r'(?i)attention|architectures?|challenges|applications?|transformers?|taxonomy',h or '')) for h in set(headings))
    survey=bool(title_survey or abstract_survey or (overview_scope and broad_organization>=2) or (len(review_scope)>=3 and broad_organization>=2))
    primary=abstract.split('\n\n',1)[0]
    primary_original=re.search(r'(?i)\bwe\s+(?:introduce\s+a\s+methodology|perform\s+an?\s+in-depth\s+analysis|conduct\s+(?:our\s+)?experiments)\b[^.]{0,230}',primary)
    primary_review=re.search(r'(?i)(?:this (?:survey|review)|we (?:provide|present|conduct)[^.]{0,80}(?:survey|review|taxonomy))',primary)
    secondary_only=bool(survey and primary_original and not primary_review and not title_survey and len(review_scope)<3)
    if secondary_only:
        survey=False
        signals.append(dict(source='abstract',quote=primary_original[0]))
    genre='survey' if survey else 'research' if research or primary_original else 'unknown'
    return dict(genre_hint=genre,is_survey_hint=True if survey else False if genre=='research' else None,
        also_has_original_research=bool(survey and primary_original),
        secondary_survey_component=secondary_only,
        decision_basis='primary_original_contribution_with_secondary_review' if secondary_only else 'article_wide_review_purpose' if survey else 'author_original_research_claim' if genre=='research' else 'insufficient_evidence',
        evidence=signals,organization_headings=list(dict.fromkeys(headings))[:80],
        organization_signal_count=broad_organization,review_status='agent_documentary_evidence',
        human_review_status='pending',is_survey_gold=None,
        limitation='Machine/agent documentary evidence only; not independently adjudicated ground truth.')
