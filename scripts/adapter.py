#!/usr/bin/env python3
"""Expand compact, source-owned research records for the unchanged workbook builder.

No network, sample facts, generated quotations, or automatic truth attestations.
Python standard library only; evidence is checked by workbook.validate.
"""
import argparse
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
from pathlib import Path
import sys
import workbook

ROOT = Path(__file__).resolve().parents[1]
CATEGORY_CODES = dict(zip(('cable','transformer','switchgear','overhead','metering','protection'), workbook.CATEGORIES))
SERIES_COLUMNS = {series:column for column,series in workbook.PRICE_COLS.items()}

def categories(value):
    if not isinstance(value,list):
        raise ValueError('categories must be an array; use [] for an unresolved draft record')
    expanded = [CATEGORY_CODES.get(v,v) for v in value]
    unknown = set(expanded)-set(workbook.CATEGORIES)
    if unknown: raise ValueError('Unknown equipment categories: '+', '.join(sorted(unknown)))
    return [c for c in workbook.CATEGORIES if c in expanded]

def initialize(as_of):
    # The dated output template and IDs are generated during compile, not authored.
    workbook.initialize(as_of)
    return {'as_of':as_of,'market_sources':[],'articles':[]}

def compile_records(compact, source_base, output_base):
    source_base=Path(source_base).resolve(); output_base=Path(output_base).resolve()
    run=workbook.initialize(compact['as_of'])
    if 'week_start' in compact or 'week_end' in compact:
        if not compact.get('week_start') or not compact.get('week_end'):
            raise ValueError('An explicit historical period needs both week_start and week_end')
        start=workbook.date(compact['week_start']); end=workbook.date(compact['week_end'])
        key=start.strftime('%Y%m%d')+'_'+end.strftime('%Y%m%d')
        run['run'].update(week_start=start.isoformat(),week_end=end.isoformat(),week_key=key)
        run['sheets']['RunControl']=[[key,start.isoformat(),end.isoformat()]]
    key=run['run']['week_key']; sheets=run['sheets']; evidence=run['evidence']
    run['publisher_org_aliases']=compact.get('publisher_org_aliases',{})
    copied={}
    def capture(value):
        if not value: return value  # Existing validator reports missing evidence.
        path=Path(str(value))
        if path.is_absolute() or source_base not in (source_base/path).resolve().parents:
            raise ValueError('Capture paths must stay below the compact JSON directory: '+str(value))
        if source_base==output_base: return str(path)
        if str(path) not in copied:
            raw=(source_base/path).read_bytes()
            dest=output_base/'evidence'/(hashlib.sha256(raw).hexdigest()+'.txt')
            dest.parent.mkdir(parents=True,exist_ok=True)
            if not dest.exists(): dest.write_bytes(raw)
            copied[str(path)]=str(dest.relative_to(output_base))
        return copied[str(path)]

    market_sources=compact.get('market_sources',[]); articles=compact.get('articles',[])
    if not isinstance(market_sources,list) or not isinstance(articles,list):
        raise ValueError('market_sources and articles must be arrays')
    # One source review covers all its observations or all its article/provider claims.
    # It must be explicitly supplied; the adapter does not infer true from file existence.
    included=[s for s in market_sources if s.get('observations')]+articles
    run['run']['semantic_review_completed']=bool(included) and all(s.get('reviewed') is True for s in included)
    month_rows={r[0][:7]:i for i,r in enumerate(sheets['MarketData'],2)}
    used_cells=set()
    for source in sorted(market_sources,key=lambda s:str(s.get('url',''))):
        observations=source.get('observations',[])
        if not isinstance(observations,list): raise ValueError('observations must be an array')
        source_file=capture(source.get('file')) if observations else None
        for obs in sorted(observations,key=lambda o:(str(o.get('month','')),str(o.get('series','')))):
            series=obs.get('series'); month=obs.get('month')
            if series not in SERIES_COLUMNS: raise ValueError('Unknown series: '+str(series))
            if month not in month_rows: raise ValueError('Observation month outside required window: '+str(month))
            row=month_rows[month]; column=SERIES_COLUMNS[series]; cell=f'MarketData!{workbook.col(column+1)}{row}'
            if cell in used_cells: raise ValueError('Duplicate observation for '+month+' '+series+'; resolve source conflict explicitly')
            used_cells.add(cell)
            raw=obs.get('raw_value')
            if raw is not None and not workbook.number(raw): raise ValueError(month+' '+series+': raw_value must be a JSON number or null')
            conversion='none'; value=raw
            if raw is not None and series=='China PPI':
                value=float(Decimal('100')+Decimal(str(raw))); conversion='100 + official output-price YoY percent'
            elif raw is not None and series=='Silicon':
                value=int(Decimal(str(raw)).quantize(Decimal('1'),rounding=ROUND_HALF_UP)); conversion='ROUND_HALF_UP(raw_value, 0)'
            sheets['MarketData'][row-2][column]=value
            benchmark,_=workbook.BENCHMARKS[series]
            locator=obs.get('locator') or source.get('locator')
            if source.get('source_vintage'):
                locator=(str(locator)+'; ' if locator else '')+'source vintage: '+str(source['source_vintage'])
            e={'cell':cell,'month':month,'series':series,'benchmark_id':benchmark,
               'source_provider':source.get('provider'),'source_url':source.get('url'),
               'retrieved_at':source.get('retrieved_at'),'source_locator':locator,
               'evidence_file':source_file,'evidence_quote':obs.get('quote'),
               'raw_value':raw,'value':value,'currency':'N/A' if series=='China PPI' else 'USD',
               'unit':workbook.PPI_UNIT if series=='China PPI' else 'metric tonne',
               'source_tier':source.get('tier'),'conversion':conversion,
               'source_review_completed':source.get('reviewed') is True}
            for k in ('limitation','source_vintage'):
                if k in source: e[k]=source[k]
            evidence['prices'].append(e)
    evidence['prices'].sort(key=lambda e:(month_rows[e['month']],SERIES_COLUMNS[e['series']]))

    ordered=sorted(articles,key=lambda a:(str(a.get('published_date','')),workbook.norm(a.get('publisher_org')),str(a.get('url',''))))
    names=sorted({s.get('name','') for a in ordered for s in a.get('suppliers',[])})
    supplier_ids={name:f'SUP{i:03d}' for i,name in enumerate(names,1)}
    for source_index,a in enumerate(ordered,1):
        sid=f'SRC{source_index:02d}'; cats=categories(a.get('categories',[]))
        suppliers=sorted(a.get('suppliers',[]),key=lambda s:(str(s.get('name','')),str(s.get('role',''))))
        supplier_list='；'.join(s.get('name','') for s in suppliers) or None
        title=a.get('title'); source_url=a.get('url')
        sheets['SourceRegister'].append([sid,key,a.get('published_date'),a.get('publisher'),title,source_url,a.get('geography'),'；'.join(cats),supplier_list])
        for cat in cats:
            sheets['MarketInsight'].append([f'MI{len(sheets["MarketInsight"])+1:03d}',key,cat,title,supplier_list,sid,source_url])
        e={'source_id':sid,'event_id':a.get('event_id'),'publisher_org':a.get('publisher_org'),
           'publisher_ownership_note':a.get('publisher_ownership_note'),'canonical_url':source_url,
           'opened_url':a.get('opened_url') or source_url,'accessed_at':a.get('retrieved_at'),
           'published_date':a.get('published_date'),'kind':a.get('kind'),
           'evidence_file':capture(a.get('file')),'evidence_quote':a.get('quote'),
           'facts':a.get('facts'),'analysis':a.get('analysis'),'source_review_completed':a.get('reviewed') is True}
        for k in ('event_date','new_disclosure','new_material_facts','date_rationale','supplier_absence_reason','interpretation_limits','publisher_origin'):
            if k in a: e[k]=a[k]
        evidence['sources'].append(e)
        for s in suppliers:
            ident=f'SI{len(sheets["SupplierInsight"])+1:03d}'; name=s.get('name','')
            own_categories=categories(s.get('categories',[]))
            sheets['SupplierInsight'].append([ident,key,supplier_ids[name],name,s.get('name_cn') or name,'；'.join(own_categories),title,sid,source_url])
            evidence['suppliers'].append({'supplier_insight_id':ident,'source_id':sid,'supplier_name':name,
                'role':s.get('role'),'evidence_quote':s.get('quote'),'locator':s.get('locator'),
                'source_review_completed':a.get('reviewed') is True})
    return run

def process(input_path,run_path):
    input_path=Path(input_path).resolve(); run_path=Path(run_path).resolve()
    if input_path==run_path: raise ValueError('Compiled run.json must not overwrite the compact input')
    compact=json.loads(input_path.read_text(encoding='utf-8'))
    run=compile_records(compact,input_path.parent,run_path.parent)
    run_path.parent.mkdir(parents=True,exist_ok=True)
    run_path.write_text(json.dumps(run,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    report=workbook.validate(run,run_path.parent)
    report_path=run_path.with_name(run_path.stem+'.validation.json')
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return run,report,report_path

def readiness(run,report):
    missing={series:[] for series in SERIES_COLUMNS}
    for row in run['sheets']['MarketData']:
        for series,column in SERIES_COLUMNS.items():
            if not workbook.number(row[column]) or row[column]<=0: missing[series].append(row[0][:7])
    m=report['metrics']
    return {'missing_market_months':missing,
        'articles':{'have':m['articles'],'minimum':10},
        'publisher_organizations':{'have':m['publisher_organizations'],'minimum':10},
        'supplier_pairs':{'have':m['supplier_pairs'],'minimum':10,'evidence_gate_passes':report['criteria']['Criterion 3']},
        'news_mix':{'bidding':m['bidding_articles'],'nonbidding':m['nonbidding_articles'],
                    'bidding_share':m['bidding_share'],'allowed_share':[0.3,0.7],
                    'passes':report['criteria']['Criterion 4']}}

def main():
    parser=argparse.ArgumentParser(description=__doc__); sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('init'); p.add_argument('--as-of',required=True); p.add_argument('--out',required=True)
    p=sub.add_parser('compile'); p.add_argument('input'); p.add_argument('--out',required=True)
    p=sub.add_parser('build'); p.add_argument('input'); p.add_argument('--out',required=True); p.add_argument('--run-out'); p.add_argument('--template',default=str(ROOT/'assets/reference.xlsx'))
    args=parser.parse_args()
    try:
        if args.command=='init':
            dest=Path(args.out)
            if dest.exists(): raise ValueError('Compact input already exists; edit it to preserve retrieved evidence')
            compact=initialize(args.as_of); dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_text(json.dumps(compact,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
            run=workbook.initialize(args.as_of)
            print(json.dumps({'compact_input':str(dest),'report_week':run['sheets']['RunControl'][0],'months':[r[0][:7] for r in run['sheets']['MarketData']]},ensure_ascii=False,indent=2)); return 0
        run_path=Path(args.out) if args.command=='compile' else Path(args.run_out or Path(args.input).with_name('run.json'))
        run,report,report_path=process(args.input,run_path)
        output=None
        if args.command=='build':
            output=Path(args.out)
            if report['status']!='PASS' and not output.stem.endswith('_DRAFT'): output=output.with_name(output.stem+'_DRAFT'+output.suffix)
            workbook.assemble(Path(args.template),run,report,output)
        representative=[]; seen=Counter()
        for error in report['errors']:
            if seen[error['criterion']]<2: representative.append(error)
            seen[error['criterion']]+=1
        print(json.dumps({'status':report['status'],'readiness':readiness(run,report),'criteria':report['criteria'],
            'errors_by_type':dict(Counter(e['criterion'] for e in report['errors'])),
            'representative_errors':representative,'run_json':str(run_path),'validation_json':str(report_path),
            'workbook':str(output) if output else None,'note':'Review attestations are supplied by the researcher; code cannot prove source authenticity.'},ensure_ascii=False,indent=2))
        return 0 if report['status']=='PASS' else 2
    except (ValueError,KeyError,TypeError,OSError) as exc:
        print('Compact input error: '+str(exc),file=sys.stderr); return 1

if __name__=='__main__': sys.exit(main())
