#!/usr/bin/env python3
"""Deterministic six-sheet workbook assembler. Python 3 standard library only.

This validates evidence consistency, not the truth/authenticity of captured web pages.
Research and independent URL/content verification remain agent responsibilities.
"""
import argparse
import calendar
import copy
import datetime as dt
import hashlib
import json
import math
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit, urlunsplit
import xml.etree.ElementTree as ET
import zipfile

NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKGREL = 'http://schemas.openxmlformats.org/package/2006/relationships'
CT = 'http://schemas.openxmlformats.org/package/2006/content-types'
ET.register_namespace('', NS)
ET.register_namespace('r', REL)

HEADERS = {
 'RunControl':['WeekKey','StartDate','EndDate'],
 'SourceRegister':['SourceID','WeekKey','PublishedDate','Publisher','ArticleTitle','SourceURL','Geography','MarketCategory','SupplierName'],
 'MarketData':['Month','Copper','Aluminium','Silicon','Currency','Unit','China PPI','Currency','Unit'],
 'MarketInsight':['MarketInsightID','WeekKey','MarketCategory','ArticleTitle','SupplierName','SourceID','SourceURL'],
 'SupplierInsight':['SupplierInsightID','WeekKey','SupplierID','SupplierName','SupplierNameCN','MarketCategory','ArticleTitle','SourceID','SourceURL'],
 'QualityCheck':['CheckID','WeekKey','CheckType','RecordID','CheckResult','IssueDescription','SourceID','SourceURL'],
}
CATEGORIES = [
 'Transmission and Distribution Cable','Transmission and Distribution Transformer',
 'Transmission and Distribution Switchgear','Transmission and Distribution Overhead Lines',
 'Electricity Metering','Electronics for Substation Protection and Control System',
]
ROLES = {'manufacturer','supplier','awarded_supplier','candidate','contractor','developer'}
PRICE_COLS = {1:'Copper',2:'Aluminium',3:'Silicon',6:'China PPI'}
BENCHMARKS = {'Copper':('WB_COPPER_MONTHLY','World Bank'), 'Aluminium':('WB_ALUMINIUM_MONTHLY','World Bank'), 'Silicon':('IMF_SILICON_LUMPS_CIF_NW_EUROPE_MONTHLY','IMF'), 'China PPI':('NBS_CHINA_PPI_OUTPUT_YOY','National Bureau of Statistics of China')}
PPI_UNIT = 'Index (same month previous year = 100)'

def tag(s): return '{'+NS+'}'+s
def norm(s): return re.sub(r'\s+','',str(s or '')).casefold()
def number(v): return type(v) in (int,float) and math.isfinite(v)
def date(v): return dt.date.fromisoformat(str(v))
def col(n):
    out=''
    while n: n,x=divmod(n-1,26); out=chr(65+x)+out
    return out
def url(u):
    try:
        s=urlsplit(str(u)); return s.scheme in ('http','https') and bool(s.hostname) and s.hostname not in ('localhost','example.com','example.org','example.net')
    except ValueError: return False
def canon(u):
    s=urlsplit(str(u)); return urlunsplit((s.scheme.lower(),s.netloc.lower(),s.path.rstrip('/'),s.query,''))
def months(end):
    k=end.year*12+end.month-2
    return [f'{(k-i)//12:04d}-{(k-i)%12+1:02d}-01' for i in range(11,-1,-1)]

def initialize(as_of):
    d=date(as_of); end=d-dt.timedelta(days=d.weekday()+1); start=end-dt.timedelta(days=6)
    key=start.strftime('%Y%m%d')+'_'+end.strftime('%Y%m%d')
    sheets={n:[] for n in HEADERS}
    sheets['RunControl']=[[key,start.isoformat(),end.isoformat()]]
    sheets['MarketData']=[[m,None,None,None,'USD','metric tonne',None,'N/A',PPI_UNIT] for m in months(d)]
    return {'schema_version':1,'run':{'as_of':as_of,'week_start':start.isoformat(),'week_end':end.isoformat(),'week_key':key,'timezone':'Asia/Hong_Kong','semantic_review_completed':False},'publisher_org_aliases':{},'sheets':sheets,'evidence':{'sources':[],'suppliers':[],'prices':[]}}

def validate(payload, base):
    errors=[]; warnings=[]; evidence_reads={}
    def fail(group,message): errors.append({'criterion':group,'message':message})
    def evidence_file(record,group):
        p=record.get('evidence_file'); q=record.get('evidence_quote')
        if not p or not isinstance(q,str) or len(q.strip())<8:
            fail(group,'Missing evidence_file or substantive evidence_quote'); return ''
        try:
            path=(base/p).resolve()
            if base.resolve() not in path.parents:
                fail(group,'Evidence must be a file below the evidence JSON directory: '+str(p)); return ''
            raw=path.read_bytes()
            if len(raw)>20_000_000: raise ValueError('Evidence file exceeds 20 MB')
            text=raw.decode('utf-8')
            if norm(q) not in norm(text): fail(group,'Quote absent from saved evidence: '+str(p))
            evidence_reads[str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}
            return text
        except (OSError,UnicodeError,ValueError) as e:
            fail(group,'Cannot read UTF-8 evidence '+str(p)+': '+str(e)); return ''
    run=payload.get('run',{}); sheets=payload.get('sheets',{}); ev=payload.get('evidence',{})
    try:
        start=date(run['week_start']); end=date(run['week_end']); asof=date(run['as_of'])
        if start.weekday()!=0 or end-start!=dt.timedelta(days=6): fail('structure','Reporting period must be Monday–Sunday')
        if end>=asof: fail('structure','Reporting week must be fully completed')
        key=start.strftime('%Y%m%d')+'_'+end.strftime('%Y%m%d')
        if run.get('week_key')!=key: fail('structure','WeekKey does not match reporting dates')
        expected_months=months(asof)
    except (KeyError,TypeError,ValueError):
        fail('structure','Invalid run dates'); start=end=asof=dt.date(2000,1,1); key='INVALID'; expected_months=[]
    if run.get('timezone')!='Asia/Hong_Kong': fail('structure','Timezone must be Asia/Hong_Kong')
    if run.get('semantic_review_completed') is not True: fail('sources','Researcher must explicitly complete semantic review; validator cannot attest source truth')
    rows={}
    for name,headers in HEADERS.items():
        rs=sheets.get(name)
        if not isinstance(rs,list): fail('structure','Missing row array '+name); rs=[]
        rows[name]=[]
        for i,r in enumerate(rs,2):
            if not isinstance(r,list) or len(r)!=len(headers): fail('structure',f'{name} row {i} must contain {len(headers)} values'); continue
            if any(type(v) not in (str,int,float,bool,type(None)) for v in r): fail('structure',f'{name} row {i} has non-scalar cell'); continue
            rows[name].append(r)
        if name not in ('MarketData','QualityCheck'):
            for i,r in enumerate(rows[name],2):
                wk=r[0] if name=='RunControl' else r[1]
                if wk!=key: fail('structure',f'{name} row {i} WeekKey mismatch')
    if rows['RunControl']!=[[key,start.isoformat(),end.isoformat()]]: fail('structure','RunControl must match run metadata')
    sr=rows['SourceRegister']; si=rows['SupplierInsight']; mi=rows['MarketInsight']; md=rows['MarketData']
    source_map={r[0]:r for r in sr}; source_ev={r.get('source_id'):r for r in ev.get('sources',[]) if isinstance(r,dict)}
    if len(source_map)!=len(sr): fail('sources','Duplicate SourceID')
    if len(source_ev)!=len(ev.get('sources',[])) or set(source_ev)!=set(source_map): fail('sources','Source evidence must match each SourceID exactly once')
    urls=[canon(r[5]) for r in sr if url(r[5])]
    if len(set(urls))!=len(sr): fail('sources','Source URLs must be valid and unique')
    title_keys=[norm(r[4]) for r in sr]
    if len(set(title_keys))!=len(sr): fail('sources','Duplicate article titles; deduplicate syndication and bid lots')
    organizations=set(); kinds=[]; supported_categories=set(); event_ids=set()
    org_aliases={norm(k):norm(v) for k,v in payload.get('publisher_org_aliases',{}).items()}
    for r in sr:
        sid=r[0]; e=source_ev.get(sid,{})
        for idx in range(8):
            if r[idx] in ('',None): fail('sources',f'{sid}: missing {HEADERS["SourceRegister"][idx]}')
        try:
            pub=date(r[2])
            if not start<=pub<=end: fail('sources',f'{sid}: publication date outside week')
            if e.get('published_date')!=r[2]: fail('sources',f'{sid}: evidence publication date differs')
            if e.get('event_date') and not start<=date(e['event_date'])<=end:
                if not (e.get('new_disclosure') is True and e.get('new_material_facts') and e.get('date_rationale')):
                    fail('sources',f'{sid}: old event requires dated new material facts and date_rationale')
        except ValueError: fail('sources',f'{sid}: invalid date')
        event_id=norm(e.get('event_id'))
        if not event_id or event_id in event_ids: fail('sources',f'{sid}: missing/duplicate canonical event_id; reposts count once')
        event_ids.add(event_id)
        org=e.get('publisher_org')
        if not org or not e.get('publisher_ownership_note'): fail('publishers',f'{sid}: missing normalized publisher organization/ownership evidence')
        else: organizations.add(org_aliases.get(norm(org),norm(org)))
        if e.get('kind') not in ('bidding','nonbidding'): fail('balance',f'{sid}: kind must be bidding or nonbidding')
        else: kinds.append(e['kind'])
        if not url(e.get('opened_url')) or not url(e.get('canonical_url')): fail('sources',f'{sid}: missing opened/canonical URLs')
        elif canon(e['canonical_url'])!=canon(r[5]): fail('sources',f'{sid}: canonical URL differs from workbook')
        try:
            access=dt.datetime.fromisoformat(str(e.get('accessed_at','')).replace('Z','+00:00'))
            if access.tzinfo is None: fail('sources',f'{sid}: access timestamp needs timezone offset')
            if access.date()>asof: fail('sources',f'{sid}: access timestamp later than run as_of')
        except ValueError: fail('sources',f'{sid}: invalid/missing ISO access timestamp')
        if not e.get('facts') or not e.get('analysis'): fail('sources',f'{sid}: substantive facts and analysis are required')
        if e.get('source_review_completed') is not True: fail('sources',f'{sid}: actual full-source review must be explicitly attested')
        if not r[8] and not e.get('supplier_absence_reason'): fail('sources',f'{sid}: blank supplier needs reason')
        cat=set(str(r[7] or '').split('；'))
        if not cat<=set(CATEGORIES): fail('scope',f'{sid}: unrecognized category')
        supported_categories.update(cat)
        evidence_file(e,'sources')
    if len(sr)<10: fail('articles',f'{len(sr)} unique articles; need at least 10')
    if len(organizations)<10: fail('publishers',f'{len(organizations)} distinct publishing organizations; need at least 10 (hosts do not count)')
    bidding=kinds.count('bidding'); share=bidding/len(sr) if sr else 0
    if len(kinds)!=len(sr) or not .3<=share<=.7: fail('balance',f'Bidding share {share:.1%}; each side must be 30–70% of all included articles')
    pairs=set(); supplier_ids={}; supplier_names={}; sup_ev={e.get('supplier_insight_id'):e for e in ev.get('suppliers',[]) if isinstance(e,dict)}
    if len(sup_ev)!=len(ev.get('suppliers',[])) or set(sup_ev)!={r[0] for r in si}: fail('suppliers','Supplier evidence must match each insight exactly once')
    for r in si:
        ident,wk,supid,name,cn,cats,title,sid,u=r; e=sup_ev.get(ident,{})
        if any(v in ('',None) for v in r): fail('suppliers',f'{ident}: all nine supplier fields required; retain source Chinese names without inventing translation')
        pair=(sid,norm(name))
        if pair in pairs: fail('suppliers',f'{ident}: duplicate source/provider pair')
        pairs.add(pair)
        if sid not in source_map or source_map[sid][4]!=title or source_map[sid][5]!=u: fail('suppliers',f'{ident}: source/title/URL mismatch')
        if supid in supplier_ids and supplier_ids[supid]!=name: fail('suppliers',f'{ident}: SupplierID maps to two names')
        if name in supplier_names and supplier_names[name]!=supid: fail('suppliers',f'{ident}: supplier name maps to two IDs')
        supplier_ids[supid]=name; supplier_names[name]=supid
        if e.get('source_id')!=sid or e.get('supplier_name')!=name or e.get('role') not in ROLES or not e.get('locator'): fail('suppliers',f'{ident}: missing or inconsistent provider role evidence')
        if e.get('source_review_completed') is not True: fail('suppliers',f'{ident}: supplier relationship review must be explicitly attested')
        text=evidence_file(source_ev.get(sid,{}),'suppliers')
        if not e.get('evidence_quote') or norm(e['evidence_quote']) not in norm(text): fail('suppliers',f'{ident}: provider quote absent from source capture')
        if norm(name) not in norm(text) and norm(cn) not in norm(text): fail('suppliers',f'{ident}: provider name absent from source capture')
        if not set(str(cats).split('；'))<=set(CATEGORIES): fail('suppliers',f'{ident}: unrecognized category')
        if sid in source_map:
            if not set(str(cats).split('；'))<=set(str(source_map[sid][7]).split('；')): fail('suppliers',f'{ident}: supplier categories exceed source categories')
            if norm(name) not in {norm(n) for n in str(source_map[sid][8] or '').split('；')}: fail('suppliers',f'{ident}: provider absent from source supplier list')
    if len(pairs)<10: fail('suppliers',f'{len(pairs)} distinct supplier/news pairs; need at least 10')
    mipairs=set()
    for r in mi:
        ident,wk,cat,title,names,sid,u=r
        if sid not in source_map or source_map[sid][4]!=title or source_map[sid][5]!=u: fail('scope',f'{ident}: source/title/URL mismatch')
        elif names!=source_map[sid][8]: fail('scope',f'{ident}: supplier list differs from SourceRegister')
        if (sid,cat) in mipairs: fail('scope',f'{ident}: duplicate source/category pair')
        mipairs.add((sid,cat))
    expected_pairs={(r[0],c) for r in sr for c in str(r[7] or '').split('；')}
    if mipairs!=expected_pairs: fail('scope','MarketInsight must contain exactly one row for each source/category pair')
    if [r[0] for r in md]!=expected_months: fail('prices','MarketData must contain exact 12-month chronological window')
    pev={e.get('cell'):e for e in ev.get('prices',[]) if isinstance(e,dict)}
    expected_cells={f'MarketData!{col(c+1)}{i}' for i in range(2,14) for c in PRICE_COLS}
    if set(pev)!=expected_cells or len(ev.get('prices',[]))!=48: fail('prices','Exactly 48 distinct price/PPI evidence records required')
    filled=0
    for i,r in enumerate(md,2):
        if (r[4],r[5],r[7],r[8])!=('USD','metric tonne','N/A',PPI_UNIT): fail('prices',f'MarketData row {i}: currency/unit mismatch')
        for c,series in PRICE_COLS.items():
            cell=f'MarketData!{col(c+1)}{i}'; e=pev.get(cell,{})
            if not number(r[c]) or r[c]<=0: fail('prices',cell+': positive numeric value required'); continue
            filled+=1
            if e.get('series')!=series or e.get('month')!=str(r[0])[:7] or e.get('value')!=r[c]: fail('prices',cell+': ledger value/series/month mismatch')
            benchmark,provider=BENCHMARKS[series]
            if e.get('benchmark_id')!=benchmark: fail('prices',cell+': exact benchmark_id required: '+benchmark)
            if e.get('source_tier')=='primary' and e.get('source_provider')!=provider: fail('prices',cell+': primary source_provider must be '+provider)
            if not e.get('source_provider'): fail('prices',cell+': source_provider required')
            if e.get('source_review_completed') is not True: fail('prices',cell+': source/benchmark/observation review must be explicitly attested')
            try:
                retrieval=dt.datetime.fromisoformat(str(e.get('retrieved_at','')).replace('Z','+00:00'))
                if retrieval.tzinfo is None or retrieval.date()>asof: fail('prices',cell+': retrieved_at needs offset and cannot exceed as_of')
            except ValueError: fail('prices',cell+': valid retrieved_at timestamp required')
            if not number(e.get('raw_value')): fail('prices',cell+': numeric raw_value missing')
            elif series=='China PPI' and abs((100+e['raw_value'])-r[c])>1e-8: fail('prices',cell+': PPI must equal 100 + official YoY percent')
            elif series=='Silicon' and math.floor(e['raw_value']+0.5)!=r[c]: fail('prices',cell+': silicon must use whole-dollar half-up rounding')
            elif series in ('Copper','Aluminium') and e['raw_value']!=r[c]: fail('prices',cell+': preserve source numeric value')
            expected_unit=PPI_UNIT if series=='China PPI' else 'metric tonne'
            expected_currency='N/A' if series=='China PPI' else 'USD'
            if (e.get('unit'),e.get('currency'))!=(expected_unit,expected_currency): fail('prices',cell+': evidence units/currency mismatch')
            if not url(e.get('source_url')) or not e.get('source_locator') or not e.get('conversion'): fail('prices',cell+': source URL/locator/conversion required')
            if e.get('source_tier') not in ('primary','secondary'): fail('prices',cell+': source_tier primary or secondary required')
            if e.get('source_tier')=='secondary':
                if not e.get('limitation'): fail('prices',cell+': secondary data require explicit limitation')
                warnings.append(cell+': secondary source; '+str(e.get('limitation','')))
            evidence_file(e,'prices')
    if filled!=48: fail('prices',f'{filled}/48 numeric values populated')
    for name,index in [('MarketInsight',0),('SupplierInsight',0)]:
        ids=[r[index] for r in rows[name]]
        if len(ids)!=len(set(ids)): fail('structure',name+': duplicate record IDs')
    criteria={
        'Criterion 1':not any(e['criterion'] in ('articles','publishers') for e in errors),
        'Criterion 2':not any(e['criterion']=='prices' for e in errors),
        'Criterion 3':not any(e['criterion']=='suppliers' for e in errors),
        'Criterion 4':not any(e['criterion']=='balance' for e in errors),
        'Criterion 5':not any(e['criterion']=='sources' for e in errors),
    }
    return {'status':'PASS' if not errors else 'DRAFT','criteria':criteria,'metrics':{'articles':len(sr),'publisher_organizations':len(organizations),'bidding_articles':bidding,'nonbidding_articles':len(sr)-bidding,'bidding_share':share,'supplier_pairs':len(pairs),'distinct_supplier_names':len(supplier_names),'numeric_market_values':filled},'category_coverage':{'covered':[c for c in CATEGORIES if c in supported_categories],'not_covered':[c for c in CATEGORIES if c not in supported_categories]},'errors':errors,'warnings':warnings,'evidence_files':evidence_reads,'verification_limit':'Mechanical PASS confirms schema/counts/evidence-file consistency only. Agent must actually open and verify every URL and claim; arbitrary fabricated captures cannot be detected by this local validator.'}

def qc_rows(payload,report):
    key=payload.get('run',{}).get('week_key','INVALID'); out=[]
    def add(kind,record,result,description,sid=None,u=None): out.append([f'QC{len(out)+1:03d}',key,kind,record,result,description,sid,u])
    add('Run status','Workbook',report['status'],json.dumps(report['metrics'],ensure_ascii=False))
    meanings={'Criterion 1':'At least 10 distinct publishing organizations AND 10 unique articles','Criterion 2':'48/48 numeric market observations with cell provenance','Criterion 3':'At least 10 unique supported provider/article pairs','Criterion 4':'Bidding and nonbidding each between 30% and 70%','Criterion 5':'Evidence consistency checked; actual source review is a separate researcher attestation, not code proof'}
    for c,passed in report['criteria'].items(): add(c,'Workbook','PASS' if passed else 'FAIL',meanings[c])
    add('Verification limits','Workbook','INFO',report['verification_limit'])
    add('Category coverage','Workbook','INFO',json.dumps(report['category_coverage'],ensure_ascii=False))
    for e in report['errors']: add('Validation issue',e['criterion'],'FAIL',e['message'])
    ev=payload.get('evidence',{})
    for e in ev.get('sources',[]):
        sid=e.get('source_id'); u=e.get('canonical_url')
        add('Publisher organization',sid,'INFO',str(e.get('publisher_org',''))+'; '+str(e.get('publisher_ownership_note','')),sid,u)
        add('Source classification',sid,'INFO',e.get('kind',''),sid,u)
        add('Date and origin',sid,'INFO',f"Published {e.get('published_date')}; event {e.get('event_date')}; {e.get('date_rationale','')}; new material facts: {e.get('new_material_facts','')}",sid,u)
        add('Verified facts',sid,'EVIDENCE',e.get('facts',''),sid,u)
        add('Market analysis',sid,'ANALYSIS',e.get('analysis',''),sid,u)
        add('Evidence access',sid,'EVIDENCE',f"Opened {e.get('opened_url')}; accessed {e.get('accessed_at')}; file {e.get('evidence_file')}; quote: {e.get('evidence_quote')}",sid,u)
        if e.get('supplier_absence_reason'): add('No supported provider',sid,'NOT DISCLOSED',e['supplier_absence_reason'],sid,u)
        if e.get('interpretation_limits'): add('Interpretation limits',sid,'INFO',e['interpretation_limits'],sid,u)
    for e in ev.get('suppliers',[]): add('Supplier role',e.get('supplier_insight_id'),'EVIDENCE',f"{e.get('supplier_name')}; role {e.get('role')}; {e.get('locator')}; {e.get('evidence_quote')}",e.get('source_id'),None)
    for e in ev.get('prices',[]): add('Price provenance',e.get('cell'),'SECONDARY' if e.get('source_tier')=='secondary' else 'EVIDENCE',f"{e.get('month')} {e.get('series')} = {e.get('value')}; raw={e.get('raw_value')}; {e.get('currency')}/{e.get('unit')}; conversion={e.get('conversion')}; locator={e.get('source_locator')}; file={e.get('evidence_file')}; quote={e.get('evidence_quote')}; {e.get('limitation','')}",None,e.get('source_url'))
    for r in payload.get('sheets',{}).get('QualityCheck',[]):
        if isinstance(r,list) and len(r)==8: add('Research note',r[3],'INFO',str(r[2])+': '+str(r[5]),r[6],r[7])
    return out

def xml_bytes(root): return ET.tostring(root,encoding='utf-8',xml_declaration=True)

def assemble(template,payload,report,target):
    with zipfile.ZipFile(template) as z: parts={n:z.read(n) for n in z.namelist()}
    # Remove all original cell strings, comments and old source hyperlinks.
    remove={n for n in parts if n=='xl/sharedStrings.xml' or n.startswith('xl/comments') or n.startswith('xl/drawings/vmldrawing')}
    for n in remove: parts.pop(n,None)
    root=ET.fromstring(parts['[Content_Types].xml'])
    for child in list(root):
        if child.get('PartName','').lstrip('/') in remove or child.get('Extension')=='vml': root.remove(child)
    parts['[Content_Types].xml']=xml_bytes(root)
    relroot=ET.fromstring(parts['xl/_rels/workbook.xml.rels'])
    for child in list(relroot):
        if child.get('Type','').endswith('/sharedStrings'): relroot.remove(child)
    parts['xl/_rels/workbook.xml.rels']=xml_bytes(relroot)
    book=ET.fromstring(parts['xl/workbook.xml'])
    sheet_names=[e.get('name') for e in book.find(tag('sheets'))]
    if sheet_names!=list(HEADERS): raise ValueError('Template sheet names/order mismatch')
    for idx,(name,headers) in enumerate(HEADERS.items(),1):
        part=f'xl/worksheets/sheet{idx}.xml'; s=ET.fromstring(parts[part]); old=s.find(tag('sheetData'))
        prototypes=list(old)
        styles=[]
        for j in (0,1,2):
            row=prototypes[min(j,len(prototypes)-1)]
            styles.append({re.sub(r'\d','',c.get('r')):c.get('s','0') for c in row})
        for el in (tag('hyperlinks'),tag('legacyDrawing')):
            for node in list(s.findall(el)): s.remove(node)
        relpath=f'xl/worksheets/_rels/sheet{idx}.xml.rels'
        rels=ET.fromstring(parts[relpath]) if relpath in parts else ET.Element('{'+PKGREL+'}Relationships')
        for child in list(rels):
            if any(child.get('Type','').endswith('/'+t) for t in ('hyperlink','comments','vmlDrawing')): rels.remove(child)
        data=qc_rows(payload,report) if name=='QualityCheck' else payload.get('sheets',{}).get(name,[])
        data=[r for r in data if isinstance(r,list)]
        count=max(2,len(data)+1); new=ET.Element(tag('sheetData')); hyperlinks=ET.Element(tag('hyperlinks'))
        for ri,values in enumerate([headers]+data,1):
            stylemap=styles[0 if ri==1 else 1+(ri%2)]
            line_max=max((len(str(v or ''))/max(8,22 if ci in (0,1) else 40) for ci,v in enumerate(values)),default=1)
            height=33.75 if ri==1 else min(240,max(40.5,math.ceil(line_max)*13.5))
            row=ET.SubElement(new,tag('row'),{'r':str(ri),'ht':str(height),'customHeight':'1'})
            for ci in range(1,len(headers)+1):
                v=values[ci-1] if ci<=len(values) else None; address=col(ci)+str(ri)
                cell_style=stylemap.get(col(ci),'0')
                if name=='QualityCheck' and ri>1 and ci==5:
                    # Existing template styles: 25=PASS, 27=LIMITATION,
                    # 29=ANALYSIS, 31=EXCLUDED; neutral body for other states.
                    cell_style={'PASS':'25','FAIL':'27','DRAFT':'27','SECONDARY':'27','LIMITATION':'27','ANALYSIS':'29','EXCLUDED':'31'}.get(str(v),stylemap.get('D','4'))
                cell=ET.SubElement(row,tag('c'),{'r':address,'s':cell_style})
                if v is None: continue
                isdate=ri>1 and ((name=='RunControl' and ci in (2,3)) or (name=='SourceRegister' and ci==3) or (name=='MarketData' and ci==1))
                if isdate:
                    try: v=(date(v)-dt.date(1899,12,30)).days
                    except ValueError: pass
                if number(v): ET.SubElement(cell,tag('v')).text=str(v)
                else:
                    cell.set('t','inlineStr'); is_=ET.SubElement(cell,tag('is')); t=ET.SubElement(is_,tag('t')); t.set('{http://www.w3.org/XML/1998/namespace}space','preserve'); t.text=str(v)
                urlcol={'SourceRegister':6,'MarketInsight':7,'SupplierInsight':9,'QualityCheck':8}.get(name)
                if ri>1 and ci==urlcol and url(v):
                    rid=f'rIdWeekly{ri}'; ET.SubElement(hyperlinks,tag('hyperlink'),{'ref':address,'{'+REL+'}id':rid})
                    ET.SubElement(rels,'{'+PKGREL+'}Relationship',{'Id':rid,'Type':REL+'/hyperlink','Target':str(v),'TargetMode':'External'})
        s.remove(old); insertion=next((i for i,e in enumerate(s) if e.tag in (tag('sheetProtection'),tag('autoFilter'),tag('mergeCells'),tag('pageMargins'),tag('tableParts'))),len(s)); s.insert(insertion,new)
        if len(hyperlinks):
            insertion=next((i for i,e in enumerate(s) if e.tag in (tag('printOptions'),tag('pageMargins'),tag('pageSetup'),tag('tableParts'))),len(s)); s.insert(insertion,hyperlinks)
        dimension=s.find(tag('dimension'))
        if dimension is None:
            dimension=ET.Element(tag('dimension')); s.insert(1 if s.find(tag('sheetPr')) is not None else 0,dimension)
        dimension.set('ref',f'A1:{col(len(headers))}{count}')
        for rel in rels:
            if rel.get('Type','').endswith('/table'):
                tname='xl/'+rel.get('Target').replace('../','').lstrip('/')
                if rel.get('Target').startswith('/'): tname=rel.get('Target').lstrip('/')
                table=ET.fromstring(parts[tname]); table.set('ref',f'A1:{col(len(headers))}{count}')
                af=table.find(tag('autoFilter'))
                if af is not None: af.set('ref',table.get('ref'))
                parts[tname]=xml_bytes(table)
        parts[part]=xml_bytes(s); parts[relpath]=xml_bytes(rels)
    target.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
        for name,content in parts.items(): z.writestr(name,content)
    with zipfile.ZipFile(target) as z:
        if z.testzip(): raise ValueError('Corrupt XLSX ZIP output')
        for n in z.namelist():
            if n.endswith('.xml'): ET.fromstring(z.read(n))

def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='command',required=True)
    init=sub.add_parser('init'); init.add_argument('--as-of',required=True); init.add_argument('--out',required=True)
    check=sub.add_parser('validate'); check.add_argument('input'); check.add_argument('--report')
    build=sub.add_parser('build'); build.add_argument('input'); build.add_argument('--template',default=str(Path(__file__).resolve().parents[1]/'assets/reference.xlsx')); build.add_argument('--out',required=True)
    args=p.parse_args()
    if args.command=='init':
        dest=Path(args.out); dest.parent.mkdir(parents=True,exist_ok=True); dest.write_text(json.dumps(initialize(args.as_of),ensure_ascii=False,indent=2),encoding='utf-8'); print(dest); return 0
    inp=Path(args.input).resolve(); payload=json.loads(inp.read_text(encoding='utf-8')); report=validate(payload,inp.parent)
    reportpath=Path(args.report) if args.command=='validate' and args.report else inp.with_name(inp.stem+'.validation.json')
    reportpath.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    if args.command=='build':
        out=Path(args.out)
        if report['status']!='PASS' and not out.stem.endswith('_DRAFT'): out=out.with_name(out.stem+'_DRAFT'+out.suffix)
        assemble(Path(args.template),payload,report,out); print('Workbook: '+str(out))
    print(json.dumps({'status':report['status'],'metrics':report['metrics'],'error_count':len(report['errors']),'report':str(reportpath)},ensure_ascii=False))
    return 0 if report['status']=='PASS' else 2

if __name__=='__main__': sys.exit(main())
