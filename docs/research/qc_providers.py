import json,glob,re,sys
from jsonschema import Draft202012Validator
S=json.load(open('docs/research/provider-data-schema-v1.json'))
V=Draft202012Validator(S)
AREAS=['access','models','plans','prices','limits','usage_interfaces']
tot={}
for f in sorted(glob.glob('docs/research/providers/*.json')):
    d=json.load(open(f)); pid=d['provider_id']
    errs=sorted(V.iter_errors(d),key=lambda e:list(e.path))
    print(f"\n## {pid}: schema-errors={len(errs)}")
    for e in errs[:4]: print('  ERR',list(e.path)[:4],e.message[:110])
    srcs={s.get('id') or s.get('source_id') for s in d.get('sources',[])}
    # source refs
    refs=set();unk=0;items=0;stat={}
    def walk(o,path=''):
        global unk,items
        if isinstance(o,dict):
            if 'status' in o and 'source_ids' in o:
                items+=1;stat[o['status']]=stat.get(o['status'],0)+1
                refs.update(o['source_ids'])
                if o['status']!='unknown' and not o['source_ids']: print('  NOSRC',path)
            for k,v in o.items(): walk(v,path+'/'+k)
        elif isinstance(o,list):
            for i,v in enumerate(o): walk(v,path+f'[{i}]')
    walk(d)
    missing=refs-srcs
    print('  meta-items',items,stat,'dangling-source-refs',sorted(missing)[:5])
    print('  areas',{a:len(d.get(a,[])) for a in AREAS},'sources',len(d['sources']))
    nosha=[s for s in d['sources'] if not s.get('content_sha256')]
    nodate=[s for s in d['sources'] if not s.get('fetched_at') and not s.get('retrieved_at')]
    print('  sources-without-sha',len(nosha),'without-date',len(nodate),'keys',sorted(d['sources'][0].keys()) if d['sources'] else None)
    txt=open(f).read()
    for pat in [r'sk-[A-Za-z0-9]{20,}',r'AIza[0-9A-Za-z_-]{30,}',r'Bearer [A-Za-z0-9]{20,}']:
        if re.search(pat,txt): print('  SECRET-PATTERN',pat)
    nonoff=[s for s in d['sources'] if s.get('kind') not in ('official',None) and 'official' not in str(s.get('kind'))]
    print('  non-official-source-kinds',[ (s.get('kind'),s.get('url','')[:50]) for s in nonoff][:3])
