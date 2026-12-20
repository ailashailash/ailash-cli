"""Metadata tagger for common audio formats. Uses keyless iTunes, Deezer and LRCLIB APIs."""
from __future__ import annotations
import argparse, csv, json, mimetypes, re, sys, time
from pathlib import Path
import requests
import mutagen
from mutagen.id3 import (ID3, ID3NoHeaderError, TIT2, TPE1, TALB, TPE2, TCON,
    TDRC, TRCK, TPOS, TENC, COMM, APIC, USLT, SYLT, TXXX, Encoding, TBPM,
    TCOM, TPUB, TCOP, TLAN, TSRC, TEXT, TOPE, TOAL, TIT1, TIT3, TPE3, TPE4,
    TSOT, TSOA, TSOP, TSO2, POPM)
from mutagen.mp3 import MP3
from mutagen.flac import FLAC, Picture
from mutagen.oggvorbis import OggVorbis
from mutagen.oggopus import OggOpus
from mutagen.mp4 import MP4, MP4Cover
from mutagen.wave import WAVE
from mutagen.aiff import AIFF

SUPPORTED = {'.mp3':'id3','.wav':'id3','.aiff':'id3','.aif':'id3','.flac':'vorbis','.ogg':'vorbis','.opus':'vorbis','.m4a':'mp4','.mp4':'mp4'}
NOISE = re.compile(r'\b(official video|official audio|official music video|lyric video|lyrics|audio|video song|full song|1080p|720p|4k|hd|remastered|with lyrics)\b', re.I)
FEATURE = re.compile(r'\b(ft\.?|feat\.?|featuring)\b.*$', re.I)
COUNTRIES = ('IN','US','GB','LK','')

def clean_query(path: Path) -> str:
    s = re.sub(r'[\[\](){}]', ' ', path.stem).replace('_',' ').replace('|',' ')
    s = NOISE.sub(' ', s); s = FEATURE.sub(' ', s)
    return re.sub(r'\s+',' ',s).strip(' -.,')

def get_json(url, params=None, headers=None):
    r=requests.get(url,params=params,headers=headers,timeout=12); r.raise_for_status(); return r.json()

def itunes(query, country):
    order=([country] if country else [])+[c for c in COUNTRIES if c != country]
    for c in order:
        try:
            p={'term':query,'media':'music','entity':'song','limit':5}
            if c:p['country']=c
            rows=get_json('https://itunes.apple.com/search',p).get('results',[])
            if rows:return rows[0]
        except requests.RequestException: pass
    return None

def image_bytes(url, upscale=False):
    if not url:return None
    urls=[re.sub(r'\d+x\d+bb\.(jpg|png)',r'1200x1200bb.\1',url)] if upscale else []
    urls.append(url)
    for u in urls:
        try:
            r=requests.get(u,timeout=15); r.raise_for_status(); return r.content
        except requests.RequestException: pass
    return None

def deezer_image(artist):
    try:
        rows=get_json('https://api.deezer.com/search/artist',{'q':artist}).get('data',[])
        return image_bytes(rows[0].get('picture_xl') or rows[0].get('picture_big')) if rows else None
    except requests.RequestException:return None

def lyrics_lookup(title,artist,album,duration):
    h={'User-Agent':'AILASH-CLI/1.0 (audio metadata utility)'}
    p={'track_name':title,'artist_name':artist}
    if album:p['album_name']=album
    if duration:p['duration']=int(round(duration))
    try:
        d=get_json('https://lrclib.net/api/get',p,h)
        if d.get('plainLyrics') or d.get('syncedLyrics'):return d
    except requests.RequestException:pass
    try:
        rows=get_json('https://lrclib.net/api/search',{'track_name':title,'artist_name':artist},h)
        if rows:
            if duration:
                close=[x for x in rows if x.get('duration') and abs(x['duration']-duration)<=3]
                if close: return close[0]
            return rows[0]
    except requests.RequestException:pass
    return None

def parse_lrc(s):
    out=[]
    for line in s.splitlines():
        m=re.match(r'\[(\d{1,2}):(\d{2})(?:[.:](\d{1,3}))?\](.*)',line.strip())
        if m:
            mm,ss,frac,txt=m.groups(); ms=int(mm)*60000+int(ss)*1000+int((frac or '0').ljust(3,'0')[:3])
            if txt.strip():out.append((txt.strip(),ms))
    return sorted(out,key=lambda x:x[1])

def technical(path,audio):
    i=audio.info
    return {'file':path.name,'size_bytes':path.stat().st_size,'duration_seconds':round(getattr(i,'length',0) or 0,2),'bitrate_bps':getattr(i,'bitrate',None),'sample_rate_hz':getattr(i,'sample_rate',None),'channels':getattr(i,'channels',None),'bit_depth':getattr(i,'bits_per_sample',None)}

def write_tags(path, meta, cover, artist_img, lyric, save_lrc):
    ext=path.suffix.lower(); kind=SUPPORTED[ext]
    audio=mutagen.File(path,easy=False)
    if audio is None: raise ValueError('Unsupported or unreadable audio file')
    if kind=='id3':
        if audio.tags is None: audio.add_tags()
        t=audio.tags
        mapping={'TIT2':'title','TPE1':'artist','TALB':'album','TPE2':'album_artist','TCON':'genre','TDRC':'date','TCOM':'composer','TPUB':'publisher','TCOP':'copyright','TLAN':'language','TSRC':'isrc','TBPM':'bpm','TIT1':'grouping','TIT3':'subtitle','TPE3':'conductor','TPE4':'remixer','TEXT':'lyricist','TOPE':'original_artist','TOAL':'original_album','TENC':'encoded_by','TSOT':'title_sort','TSOA':'album_sort','TSOP':'artist_sort','TSO2':'album_artist_sort'}
        classes={c.__name__:c for c in [TIT2,TPE1,TALB,TPE2,TCON,TDRC,TCOM,TPUB,TCOP,TLAN,TSRC,TBPM,TIT1,TIT3,TPE3,TPE4,TEXT,TOPE,TOAL,TENC,TSOT,TSOA,TSOP,TSO2]}
        for frame,key in mapping.items():
            if meta.get(key):t[frame]=classes[frame](encoding=Encoding.UTF8,text=str(meta[key]))
        if meta.get('track_number'):t['TRCK']=TRCK(encoding=3,text=str(meta['track_number'])+(('/'+str(meta['track_total'])) if meta.get('track_total') else ''))
        if meta.get('disc_number'):t['TPOS']=TPOS(encoding=3,text=str(meta['disc_number'])+(('/'+str(meta['disc_total'])) if meta.get('disc_total') else ''))
        t['COMM']=COMM(encoding=3,lang='eng',desc='',text='Tagged by AILASH CLI')
        for k,v in meta.items():
            if k not in set(mapping.values())|{'track_number','track_total','disc_number','disc_total'} and v:t.add(TXXX(encoding=3,desc=k.upper(),text=str(v)))
        if cover:t.add(APIC(encoding=3,mime='image/jpeg',type=3,desc='Cover',data=cover))
        if artist_img:t.add(APIC(encoding=3,mime='image/jpeg',type=8,desc='Artist',data=artist_img))
        if lyric:
            if lyric.get('plainLyrics'):t.add(USLT(encoding=3,lang='eng',desc='',text=lyric['plainLyrics']))
            if lyric.get('syncedLyrics'):
                entries=parse_lrc(lyric['syncedLyrics'])
                if entries:t.add(SYLT(encoding=3,lang='eng',format=2,type=1,desc='',text=entries))
        audio.save(v2_version=3)
    elif kind=='vorbis':
        a=audio; mapping={'title':'TITLE','artist':'ARTIST','album':'ALBUM','album_artist':'ALBUMARTIST','genre':'GENRE','date':'DATE','composer':'COMPOSER','publisher':'PUBLISHER','copyright':'COPYRIGHT','language':'LANGUAGE','isrc':'ISRC','bpm':'BPM','encoded_by':'ENCODEDBY','comment':'COMMENT'}
        for k,v in meta.items():
            if v:a[mapping.get(k,k.upper())]=str(v)
        if lyric:
            if lyric.get('plainLyrics'):a['LYRICS']=lyric['plainLyrics']
            if lyric.get('syncedLyrics'):a['SYNCEDLYRICS']=lyric['syncedLyrics']
        if ext=='.flac' and cover:
            p=Picture();p.data=cover;p.type=3;p.mime='image/jpeg';p.desc='Cover';a.clear_pictures();a.add_picture(p)
        elif cover or artist_img:
            import base64
            blocks=[]
            for data,ptype,desc in ((cover,3,'Cover'),(artist_img,8,'Artist')):
                if data:
                    p=Picture();p.data=data;p.type=ptype;p.mime='image/jpeg';p.desc=desc;blocks.append(base64.b64encode(p.write()).decode())
            if blocks:a['metadata_block_picture']=blocks
        if ext=='.flac' and artist_img:
            p=Picture();p.data=artist_img;p.type=8;p.mime='image/jpeg';p.desc='Artist';a.add_picture(p)
        a.save()
    else:
        a=audio
        for k,atom in {'title':'\xa9nam','artist':'\xa9ART','album':'\xa9alb','album_artist':'aART','genre':'\xa9gen','date':'\xa9day','composer':'\xa9wrt','comment':'\xa9cmt'}.items():
            if meta.get(k):a[atom]=[str(meta[k])]
        if meta.get('track_number'):a['trkn']=[(int(meta['track_number']),int(meta.get('track_total') or 0))]
        if lyric and lyric.get('plainLyrics'):a['\xa9lyr']=[lyric['plainLyrics']]
        if cover:a['covr']=[MP4Cover(cover,imageformat=MP4Cover.FORMAT_JPEG)]
        if artist_img:a['----:com.apple.iTunes:ARTIST_IMAGE']=[artist_img]
        a.save()
    if save_lrc and lyric and lyric.get('syncedLyrics'):path.with_suffix('.lrc').write_text(lyric['syncedLyrics'],encoding='utf-8')

def run(folder,recursive=False,dry_run=False,force=False,country='LK',no_lyrics=False,no_cover=False,no_artist_image=False,formats='',save_lrc=False,write_info_json=False,extras=None):
    root=Path(folder).expanduser().resolve()
    if not root.is_dir():raise SystemExit(f'Folder not found: {root}')
    allowed={'.'+x.strip().lower().lstrip('.') for x in formats.split(',') if x.strip()} if formats else set(SUPPORTED)
    files=sorted(p for p in (root.rglob('*') if recursive else root.iterdir()) if p.is_file() and p.suffix.lower() in SUPPORTED and p.suffix.lower() in allowed)
    if not files:print('No supported audio files found.');return
    rows=[]
    print(f'AILASH SONG TAGGER | {len(files)} audio files | {"PREVIEW" if dry_run else "WRITE MODE"}')
    for n,path in enumerate(files,1):
        print(f'[{n}/{len(files)}] {path.relative_to(root)}')
        try:
            audio=mutagen.File(path)
            if audio is None:raise ValueError('Cannot read audio')
            if not force and audio.tags and (audio.tags.get('TIT2') or audio.tags.get('TITLE') or audio.tags.get('\xa9nam')):
                print('  SKIP: already tagged (use --force)');rows.append([str(path.relative_to(root)),'SKIPPED']);continue
            query=clean_query(path)
            if not query:raise ValueError('Empty search query')
            result=itunes(query,country)
            if not result:print('  NOT FOUND on iTunes');rows.append([str(path.relative_to(root)),'NOT_FOUND']);continue
            title=result.get('trackName','');artist=result.get('artistName','');album=result.get('collectionName','')
            date=result.get('releaseDate','')
            meta={'title':title,'artist':artist,'album':album,'album_artist':result.get('collectionArtistName') or artist,'genre':result.get('primaryGenreName') or path.parent.name,'date':date[:10] if date else '', 'year':date[:4] if date else '', 'track_number':result.get('trackNumber'),'track_total':result.get('trackCount'),'disc_number':result.get('discNumber'),'disc_total':result.get('discCount'),'encoded_by':'AILASH','comment':'Tagged by AILASH CLI'}
            meta.update(extras or {})
            duration=getattr(audio.info,'length',0) or 0
            cover=None if no_cover else image_bytes(result.get('artworkUrl100',''),True)
            artist_img=None if no_artist_image else deezer_image(artist)
            lyric=None if no_lyrics else lyrics_lookup(title,artist,album,duration)
            print(f'  MATCH: {title} — {artist} | {album}')
            if dry_run:rows.append([str(path.relative_to(root)),'DRY_RUN']);continue
            write_tags(path,meta,cover,artist_img,lyric,save_lrc)
            tech=technical(path,audio)
            if write_info_json:path.with_suffix(path.suffix+'.info.json').write_text(json.dumps({'metadata':meta,'technical':tech},ensure_ascii=False,indent=2),encoding='utf-8')
            rows.append([str(path.relative_to(root)),'TAGGED',title,artist,album])
            print('  TAGGED successfully')
        except Exception as e:
            rows.append([str(path.relative_to(root)),'ERROR',str(e)]);print(f'  ERROR: {e}')
        time.sleep(.2)
    if not dry_run:
        with (root/'ailash_tagging_report.csv').open('w',newline='',encoding='utf-8-sig') as f:
            w=csv.writer(f);w.writerow(['file','status','title','artist','album']);w.writerows(rows)
        print(f'Report: {root / "ailash_tagging_report.csv"}')

def add_parser(sub):
    p=sub.add_parser('tag',help='Find and write music metadata, artwork and lyrics')
    p.add_argument('folder');p.add_argument('-r','--recursive',action='store_true');p.add_argument('--dry-run',action='store_true');p.add_argument('--force',action='store_true');p.add_argument('--country',default='LK');p.add_argument('--no-lyrics',action='store_true');p.add_argument('--no-cover',action='store_true');p.add_argument('--no-artist-image',action='store_true');p.add_argument('--formats',default='');p.add_argument('--save-lrc-files',action='store_true');p.add_argument('--write-info-json',action='store_true');p.add_argument('--extra',action='append',default=[],metavar='KEY=VALUE')
    return p

def dispatch(args):
    extras={}
    for item in args.extra:
        if '=' not in item:raise SystemExit(f'Invalid --extra {item!r}; use KEY=VALUE')
        k,v=item.split('=',1);extras[k.strip().lower().replace('-','_')]=v.strip()
    run(args.folder,args.recursive,args.dry_run,args.force,args.country.upper(),args.no_lyrics,args.no_cover,args.no_artist_image,args.formats,args.save_lrc_files,args.write_info_json,extras)
