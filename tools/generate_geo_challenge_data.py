"""Regenerate the bundled offline geography question bank from public data.

Download `cty.dat`, `capitals.json`, `iso.json` and `geo.json` from the URLs
recorded in docs/GLOBUS-GEOGRAPHY.md. Pass their directory with --source.
There is NO network use during gameplay and no runtime GIS dependency.
"""
import argparse
import json, math, re, unicodedata, collections
from pathlib import Path

parser=argparse.ArgumentParser()
parser.add_argument('--source', type=Path, required=True, help='directory with the four source snapshots')
parser.add_argument('--out', type=Path, default=Path(__file__).resolve().parents[1] / 'radio_arcade/data/geo_challenge.json')
options=parser.parse_args()
ROOT=options.source

def norm(s):
    return re.sub(r'[^a-z0-9]','',unicodedata.normalize('NFKD',s).encode('ascii','ignore').decode().lower())

# Longitudes in CTY.DAT are positive-west; normalize to positive-east.
entities=[]
for item in ROOT.joinpath('cty.dat').read_text(encoding='utf-8-sig').split(';'):
    lines=[line.strip() for line in item.splitlines() if line.strip()]
    if not lines:continue
    header=lines[0].split(':')
    if len(header)<8:continue
    try:
        entity,latitude,longitude,primary=header[0].strip(),float(header[4]),-float(header[5]),header[7].strip().upper()
    except (ValueError,IndexError):continue
    if not primary or primary.startswith('*'):continue
    if not (-90<=latitude<=90 and -180<=longitude<=180):continue
    entities.append(dict(entity=entity,prefix=primary,lat=round(latitude,3),lon=round(longitude,3)))
print('DXCC',len(entities),'unique prefixes',len({r['prefix'] for r in entities}))

geo=json.loads(ROOT.joinpath('geo.json').read_text())['features']
byiso={}
for feature in geo:
    iso=feature['properties'].get('ISO_A2')
    if iso and iso!='-99':byiso[iso]=feature

# Use largest continuous landmass for a stable, defensible central *land*
# position (rather than a mean of far-flung islands that falls into the sea).
# Even when the geometry crosses ±180°, unwrap its ring before area computation.
def ring_centroid(raw):
    pts=[]
    last=None
    for lon,lat in raw:
        lon=float(lon);lat=float(lat)
        if last is not None:
            while lon-last>180:lon-=360
            while lon-last < -180:lon+=360
        pts.append((lon,lat));last=lon
    area=mx=my=0.
    for (x1,y1),(x2,y2) in zip(pts,pts[1:]+pts[:1]):
        cross=x1*y2-x2*y1;area+=cross;mx+=(x1+x2)*cross;my+=(y1+y2)*cross
    if abs(area)<1e-5:return None
    lon=mx/(3*area);lat=my/(3*area)
    return abs(area),round(lat,3),round((lon+180)%360-180,3)

def main_centroid(feature):
    shape=feature['geometry'];sets=[shape['coordinates']] if shape['type']=='Polygon' else shape['coordinates']
    candidates=[x for poly in sets if poly for x in [ring_centroid(poly[0])] if x]
    if not candidates:return None
    _,lat,lon=max(candidates)
    return lat,lon

capitals=json.loads(ROOT.joinpath('capitals.json').read_text())
isos=json.loads(ROOT.joinpath('iso.json').read_text())
iso_by_name={norm(x['country']):x['abbreviation'] for x in isos}
cty_by_name={norm(x['entity']):x for x in entities}
cty_alias={'unitedstates':'unitedstates','unitedkingdom':'england','russia':'asiaticrussia',
           'southkorea':'republicofkorea','northkorea':'democraticpeoplesrepofkorea',
           'turkey':'turkiye','eswatini':'swaziland','czechrepublic':'czechrepublic',
           'thedemocraticrepublicofcongo':'demrepofcongo',
           'ivorycoast':'ivorycoast','capeverde':'capeverde','moldova':'moldova',
           'myanmar':'myanmar','burma':'myanmar','tanzania':'tanzania',
           'fijiislands':'fiji','vietnamsocialistrepof':'vietnam'}
# Avoid ambiguous/disputed overseas dependent regions in ordinary country mode
exclusions={norm(n) for n in ('England','Scotland','Northern Ireland','Wales','Vetican City',
                                'Bouvet Island','French Southern territories','Netherlands Antilles',
                                'Heard Island and McDonald Islands','Antarctica','Pitcairn')}
capital_overrides={'algeria':'Algiers','kazakhstan':'Astana','myanmar':'Naypyidaw',
                   'cotedivoire':'Yamoussoukro','ukraine':'Kyiv','unitedstates':'Washington, D.C.',
                   'southafrica':'Pretoria','indonesia':'Jakarta','pakistan':'Islamabad',
                   'burundi':'Gitega','eswatini':'Mbabane','tanzania':'Dodoma','palau':'Ngerulmud',
                   'turkey':'Ankara','turkiye':'Ankara','benin':'Porto-Novo'}
country_rows=[];lost=[]
for record in capitals:
    name=record['country']; city=record['city']; key=norm(name)
    if not city or key in exclusions:continue
    iso=iso_by_name.get(key)
    feature=byiso.get(iso)
    coord=main_centroid(feature) if feature else None
    entity=cty_by_name.get(key) or cty_by_name.get(cty_alias.get(key,''))
    if not coord and entity:coord=(entity['lat'],entity['lon'])
    if not coord:
        lost.append(name);continue
    capital=capital_overrides.get(key,city)
    country_rows.append(dict(country=name,capital=capital,lat=coord[0],lon=coord[1],
                             iso=iso or ''))
print('countries',len(country_rows),'missing',len(lost),lost)
# Prevent duplicate country/capital prompts and skip null/obsolete aliases.
unique={}
for row in country_rows:
    unique[row['country']]=row
country_rows=sorted(unique.values(),key=lambda x:x['country'])
# Duplicate capitals are valid in reality but don't make a click prompt ambiguous.
used=collections.Counter(norm(r['capital']) for r in country_rows)
print('capital duplicates',[(r['country'],r['capital']) for r in country_rows if used[norm(r['capital'])]>1])
# Skip prefix ambiguity among several entities; suffix like /P is not primary.
counts=collections.Counter(r['prefix'] for r in entities)
entities=sorted(entities,key=lambda x:x['entity'])
print('prefix duplicate entries:',[(r['entity'],r['prefix']) for r in entities if counts[r['prefix']]>1][:30])
result={'schema':1,'countries':country_rows,'entities':entities}
out=options.out
out.parent.mkdir(parents=True,exist_ok=True)
out.write_text(json.dumps(result,ensure_ascii=False,separators=(',',':'))+'\n')
print('Saved',out,'bytes',out.stat().st_size)
