
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AILASH RENAMER - Enhanced Kali Linux Version (AILASH LABS)

* Removes all junk tags such as HD, 720p, WEB-DL, x264, etc.
* Movies without a year:
  Identifies them using OMDb and renames them as "Movie Name (2019)".
  (OMDb API key required.)
* Web series:
  Renames episodes as "<Episode Name> Season 01 Epi 05".
  Episode names are retrieved from TVMaze (FREE, NO API KEY REQUIRED).
  If unavailable, uses the episode name from the filename.
  If that is also unavailable, uses "<Show> Season 01 Epi 05".
* Supports episode formats:
  S01E05 / S01 E05 / S02 EP 06 / 1x06 /
  Season 1 Episode 5 and more.
* Scans the complete folder tree before making any changes.
* Shows a full preview and waits for confirmation before renaming.
* Optional subfolder renaming with --rename-folders (root folder is never renamed).
* Optional sidecar renaming (subtitles and matching files) can be disabled.
* Safe preview mode: --dry-run (never changes files).
* Undo the last operation: --undo

Usage:
    python3 ailash_renamer.py /path/to/movies
    python3 ailash_renamer.py /path/to/movies --rename-folders
    python3 ailash_renamer.py /path/to/movies --dry-run
    python3 ailash_renamer.py /path/to/movies --undo
"""

import os, re, sys, json, string, time, argparse
import urllib.request, urllib.parse, urllib.error
from datetime import datetime

VIDEO_EXT = {'.mkv', '.mp4', '.avi', '.mov', '.m4v', '.wmv', '.flv', '.webm', '.mpg', '.mpeg'}
THIS_YEAR = datetime.now().year
G, R, Y, C, D, X = '\033[92m', '\033[91m', '\033[93m', '\033[96m', '\033[90m', '\033[0m'

# ---- Junk tokens: everything from the first matching tag onward is removed ----
JUNK = re.compile(
    r'^(?:\d{3,4}p|4k|uhd|fhd|hd|hdr\d*|webdl|webrip|bluray|brrip|bdrip|hdrip|dvdrip|dvdscr|'
    r'hdtv|hdcam|hdtc|hdts|camrip|x26[45]|h26[45]|hevc|xvid|divx|aac\d*|ac3|eac3|dts|ddp?|'
    r'atmos|10bit|8bit|esubs?|msubs?|dual|yts|yify|rarbg|ettv|eztv|amzn|nf|dsnp|hmax|atvp|'
    r'proper|repack|remux|unrated|\d{2,3}kbps|kbps)$', re.I)

# Safe words to remove only from episode titles (languages and group tags)
EP_JUNK = re.compile(
    r'^(?:web|hq|tam|tel|hin|eng|mal|kan|tamil|telugu|hindi|english|malayalam|kannada|'
    r'combined|complete|dubbed|subbed|sub|subs)$', re.I)

INDIC = re.compile(r'[\u0900-\u097F\u0B80-\u0BFF\u0C00-\u0C7F]')

SERIES_PATTERNS = [
    re.compile(r'\bS(\d{1,2})[\s-]*(?:EP(?:ISODE|I)?|E)\s*(\d{1,3})\b', re.I),
    re.compile(r'\bSeason\s*(\d{1,2})\s*[-,]?\s*(?:Epi(?:sode)?|Ep|E)\s*(\d{1,3})\b', re.I),
    re.compile(r'\b(\d{1,2})x(\d{2,3})\b', re.I),
]

SEASON_PACK = re.compile(r'\bS(\d{1,2})\s+(?:COMBINED|COMPLETE|FULL)\b', re.I)

OMDB_KEY = None
OMDB_OK = True
TV_OK = True
_fails = {'omdb': 0, 'tv': 0}
_omdb_cache, _tv_show_cache, _tv_eps_cache = {}, {}, {}


# ===================== NETWORK HELPERS =====================

def _warn(msg):
    sys.stdout.write('\r\033[K' + Y + '! ' + msg + X + '\n')


def http_json(url, timeout=8):
    req = urllib.request.Request(url, headers={'User-Agent': 'ailash-renamer/1.0'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))


def tv_get(url):
    """TVMaze GET request. 404 means not found. Disables TVMaze after 3 network failures."""
    global TV_OK

    if not TV_OK:
        return None

    err = ''

    for attempt in (1, 2):
        try:
            data = http_json(url)
            _fails['tv'] = 0
            return data

        except urllib.error.HTTPError as e:
            if e.code == 404:
                _fails['tv'] = 0
                return None

            if e.code == 429 and attempt == 1:
                time.sleep(2)
                continue

            err = f'HTTP {e.code}'

        except Exception as e:
            err = f'{type(e).__name__}: {e}'

        break

    _fails['tv'] += 1

    if _fails['tv'] >= 3:
        TV_OK = False
        _warn(
            f'TVMaze lookup disabled ({err}). '
            'Episode names will only be extracted from filenames.'
        )

    return None


def omdb(params):
    global OMDB_OK

    if not OMDB_KEY or not OMDB_OK:
        return None

    key = json.dumps(params, sort_keys=True)

    if key in _omdb_cache:
        return _omdb_cache[key]

    url = 'https://www.omdbapi.com/?' + urllib.parse.urlencode(
        {**params, 'apikey': OMDB_KEY}
    )

    try:
        data = http_json(url, timeout=6)
        _fails['omdb'] = 0

    except Exception as e:
        _fails['omdb'] += 1

        if _fails['omdb'] >= 3:
            OMDB_OK = False
            _warn(f'OMDb lookup disabled ({type(e).__name__}: {e}).')

        return None

    err = (data or {}).get('Error', '').lower()

    if 'limit' in err:
        OMDB_OK = False
        _warn('OMDb daily limit reached (free key = 1,000 requests/day).')

    elif 'invalid api key' in err:
        OMDB_OK = False
        _warn('Invalid OMDb API key.')

    _omdb_cache[key] = data

    return data


# ===================== TVMAZE SHOW / EPISODE LOOKUP =====================

def norm(x):
    return re.sub(r'[^a-z0-9]', '', x.lower())


def tv_show(show, hint):
    """
    Returns (info, why).

    info = {
        'name': show name,
        'year': release year,
        'eps': {(season, episode): episode title}
    }
    """

    key = (norm(show), hint)

    if key in _tv_show_cache:
        return _tv_show_cache[key]

    info, why = None, ''

    res = tv_get(
        'https://api.tvmaze.com/search/shows?' +
        urllib.parse.urlencode({'q': show})
    )

    if res:
        cands = [r['show'] for r in res]
        q = norm(show)

        exact = [c for c in cands if norm(c['name']) == q]

        if not exact:
            sub = [
                c for c in cands
                if len(norm(c['name'])) >= 4 and norm(c['name']) in q
            ]

            sub.sort(key=lambda c: len(norm(c['name'])), reverse=True)
            exact = sub[:1]

        def yr(c):
            m = re.match(r'(\d{4})', c.get('premiered') or '')
            return int(m.group(1)) if m else None

        pick = None

        if len(exact) == 1:
            pick = exact[0]

        elif len(exact) > 1:
            older = [
                c for c in exact
                if hint and yr(c) and yr(c) <= hint
            ]

            if older:
                pick = max(older, key=yr)
            else:
                why = 'Multiple shows have the same name; no year available. Skipping episode title.'

        if pick:
            eps = tv_get(
                f"https://api.tvmaze.com/shows/{pick['id']}/episodes"
            )

            if eps:
                info = {
                    'name': pick['name'],
                    'year': yr(pick) or '?',
                    'eps': {
                        (e['season'], e['number']): e['name']
                        for e in eps
                        if e.get('number') is not None and e.get('name')
                    }
                }
            else:
                why = 'Episode list unavailable on TVMaze.'

        elif not why:
            why = 'Show not found on TVMaze.'

    _tv_show_cache[key] = (info, why)

    return info, why


# ===================== FILENAME PARSING =====================

def is_junk(t):
    t = t.strip('+')
    return bool(JUNK.match(t) or JUNK.match(t.split('-')[0]))


def is_ep_junk(t):
    return (
        is_junk(t)
        or bool(EP_JUNK.match(t.strip('+-')))
        or bool(INDIC.search(t))
    )


def is_year(t):
    return bool(re.fullmatch(r'(19|20)\d\d', t)) and int(t) <= THIS_YEAR + 1


def prep(stem):
    s = stem

    s = re.sub(r'^\s*www\.\S+?\s*[-–]+\s*', '', s, flags=re.I)
    s = re.sub(r'^\s*\[[^\]]*\]\s*', '', s)

    s = re.sub(r'(?i)\bweb[-. _]?(dl|rip)\b', ' webdl ', s)
    s = re.sub(r'(?i)\bblu[-. ]?ray\b', ' bluray ', s)
    s = re.sub(r'(?i)\bh[. ]?26([45])\b', r' h26\1 ', s)

    s = re.sub(
        r'(?i)\b(?:dd\+?|ddp|aac|ac3|dts|eac3)?[ ._-]?[257][. ][01]\s*-\s*(\d+)\s*kbps',
        r' \1kbps ',
        s
    )

    s = re.sub(
        r'(?i)\b(?:dd\+?|ddp|aac|ac3|dts|eac3)?[ ._-]?[257]\.[01]\b',
        ' ',
        s
    )

    s = re.sub(r'(?i)\byts[. ]?(?:mx|am|ag|lt)\b', ' yts ', s)
    s = re.sub(r'[._\[\]\(\)\{\}]', ' ', s)

    return re.sub(r'\s+', ' ', s).strip()


def split_title_year(text):
    toks = text.split()

    junk_i = next(
        (i for i, t in enumerate(toks) if i > 0 and is_junk(t)),
        len(toks)
    )

    yrs = [
        i for i, t in enumerate(toks)
        if i > 0 and is_year(t)
    ]

    before = [i for i in yrs if i < junk_i]
    y = before[-1] if before else (yrs[0] if yrs else None)

    end = min(junk_i, y) if y is not None else junk_i

    title = ' '.join(toks[:end]).strip(' -')

    return title, (int(toks[y]) if y is not None else None)


def clean_ep_title(text):
    out = []

    for t in text.split():
        if is_ep_junk(t):
            break
        out.append(t)

    s = ' '.join(out).strip(' -+')

    s = re.sub(
        r'(?i)^(?:epi(?:sode)?|ep)\s*\d+\s*[-:]?\s*',
        '',
        s
    ).strip(' -+')

    return s if re.search(r'[A-Za-z]', s) else ''


def tidy(name, colon=''):
    name = re.sub(r'\s*:\s+', colon, name) if colon else name.replace(':', '')
    name = re.sub(r'[\\/*?"<>|]', '', name)
    name = re.sub(r'\s+', ' ', name).strip(' .')

    if name == name.lower() or name == name.upper():
        name = string.capwords(name)

    return name


def show_from_folder(d):
    p = os.path.basename(d)

    if re.match(r'(?i)^(season|series|s)\s*\d+$', p.strip()):
        p = os.path.basename(os.path.dirname(d))

    return split_title_year(prep(p))[0]


def year_hint(path, text):
    d = os.path.dirname(path)

    for txt in (
        text,
        os.path.basename(d),
        os.path.basename(os.path.dirname(d)),
        os.path.basename(os.path.dirname(os.path.dirname(d)))
    ):
        ys = [
            int(y)
            for y in re.findall(r'(?<!\d)((?:19|20)\d\d)(?!\d)', txt)
            if int(y) <= THIS_YEAR + 1
        ]

        if ys:
            return ys[0]

    return None


def analyse(path):
    """Returns (new_stem, kind, identified, note)."""

    d, f = os.path.split(path)
    stem = os.path.splitext(f)[0]
    s = prep(stem)

    m = None

    for p in SERIES_PATTERNS:
        m = p.search(s)

        if m:
            break

    # ---------------- WEB SERIES ----------------

    if m:
        season, ep = int(m.group(1)), int(m.group(2))
        rest = s[m.end():]

        show = (
            split_title_year(s[:m.start()])[0]
            or show_from_folder(os.path.abspath(d))
        )

        if not show:
            return tidy(s), 'series', False, 'Show name not identified.'

        mr = re.match(r'^\s*[-–]\s*E?(\d{1,3})\b', rest)

        if mr:
            return (
                tidy(f'{show} Season {season:02d} Epi {ep:02d}-{int(mr.group(1)):02d}'),
                'series',
                True,
                'Multi-episode file.'
            )

        info, why = tv_show(show, year_hint(path, stem))

        canon = info['name'] if info else show
        ept, note = '', ''

        if info:
            ept = info['eps'].get((season, ep), '')

            note = (
                f"Episode title from TVMaze: {info['name']} ({info['year']})"
                if ept else 'Episode not found on TVMaze.'
            )

        elif why:
            note = why

        if not ept:
            ept = clean_ep_title(rest)

            if ept:
                note = (note + ', ' if note else '') + 'Extracted from filename.'

        if not ept:
            note = (note + ', ' if note else '') + 'Episode title unavailable.'

        name = (
            f'{tidy(ept, " - ") if ept else tidy(canon)} '
            f'Season {season:02d} Epi {ep:02d}'
        )

        return name, 'series', bool(ept), note

    # Season pack: "I Am Groot S02 COMBINED ..."

    mp = SEASON_PACK.search(s)

    if mp:
        show = (
            split_title_year(s[:mp.start()])[0]
            or show_from_folder(os.path.abspath(d))
        )

        if show:
            return (
                tidy(f'{show} Season {int(mp.group(1)):02d} Complete'),
                'series',
                True,
                'Season pack.'
            )

    # ---------------- MOVIES ----------------

    title, year = split_title_year(s)

    if not title:
        return tidy(s), 'movie', False, 'Movie title not identified.'

    if year:
        return f'{tidy(title)} ({year})', 'movie', True, ''

    r = omdb({'t': title, 'type': 'movie'})

    if r and r.get('Response') == 'True':
        ym = re.match(r'(19|20)\d\d', r.get('Year', ''))

        if ym:
            return (
                f"{tidy(r.get('Title') or title)} ({ym.group(0)})",
                'movie',
                True,
                'Year retrieved from OMDb.'
            )

    why = (
        'Unable to identify year.'
        if OMDB_KEY and OMDB_OK
        else 'Year unavailable (OMDb API key missing or disabled).'
    )

    return tidy(title), 'movie', False, why


# ===================== FILE OPERATIONS =====================

def scan(root, recursive):
    files = []

    for dp, dn, fn in os.walk(root):
        dn[:] = sorted(d for d in dn if not d.startswith('.'))

        for f in sorted(fn):
            if os.path.splitext(f)[1].lower() in VIDEO_EXT:
                files.append(os.path.join(dp, f))

        if not recursive:
            break

    return files


def sidecars(path):
    d, f = os.path.split(path)
    stem = os.path.splitext(f)[0]

    out = []

    for g in os.listdir(d):
        gp = os.path.join(d, g)

        if (
            g != f
            and g.startswith(stem + '.')
            and os.path.isfile(gp)
            and os.path.splitext(g)[1].lower() not in VIDEO_EXT
        ):
            out.append((g, g[len(stem):]))

    return out


def undo(root):
    logs = sorted(
        x for x in os.listdir(root)
        if x.startswith('.ailash_rename_log_') and x.endswith('.json')
    )

    if not logs:
        print(R + 'No rename log file found for undo.' + X)
        return

    lp = os.path.join(root, logs[-1])

    with open(lp, encoding='utf-8') as fh:
        pairs = json.load(fh)

    n = 0

    for old, new in reversed(pairs):
        if os.path.exists(new) and not os.path.exists(old):
            os.rename(new, old)
            n += 1

    os.rename(lp, lp + '.undone')

    print(G + f'Successfully restored {n} files.' + X)


def live_scan_and_rename(root, recursive=True, rename_folders=False,
                         no_sidecars=False, dry_run=False):
    """Scan incrementally and rename each item immediately after analysis.

    A persistent JSON log is updated after every successful rename so Ctrl+C
    never loses the undo history for already completed operations.
    """
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    log_path = os.path.join(root, f'.ailash_rename_log_{stamp}.json')
    log = []
    scanned = renamed = unchanged = skipped = folder_renamed = 0

    def save_log():
        if not dry_run and log:
            tmp = log_path + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as fh:
                json.dump(log, fh, ensure_ascii=False, indent=1)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, log_path)

    def safe_move(src, dst):
        if os.path.abspath(src) == os.path.abspath(dst):
            return False
        if os.path.exists(dst):
            print(f'{Y}SKIP: destination already exists: {dst}{X}')
            return False
        os.rename(src, dst)
        log.append([src, dst])
        save_log()
        return True

    print(f'\n{C}AILASH RENAMER — LIVE SCAN & INSTANT RENAME{X}')
    print(f'{D}Each item is renamed immediately after it is scanned. Press Ctrl+C to stop.{X}')
    print(f'{Y}Dry-run mode: no changes will be made.{X}\n' if dry_run else '')

    try:
        # Bottom-up traversal allows a directory to be renamed only after all
        # files and child directories inside it have been processed.
        walker = os.walk(root, topdown=False) if recursive else [(root, [], os.listdir(root))]
        for dp, dn, fn in walker:
            if os.path.basename(dp).startswith('.'):
                continue

            video_names = sorted(
                f for f in fn
                if os.path.splitext(f)[1].lower() in VIDEO_EXT
            )

            for filename in video_names:
                src = os.path.join(dp, filename)
                if not os.path.isfile(src):
                    continue
                scanned += 1
                rel = os.path.relpath(src, root)
                print(f'{C}[SCAN {scanned}] {rel}{X}')

                old_stem, ext = os.path.splitext(filename)
                try:
                    new_stem, kind, identified, note = analyse(src)
                except Exception as exc:
                    skipped += 1
                    print(f'{R}ERROR analysing {rel}: {exc}{X}')
                    continue

                if new_stem == old_stem:
                    unchanged += 1
                    print(f'{D}UNCHANGED: {rel}{X}')
                    continue

                dst = os.path.join(dp, new_stem + ext)
                if os.path.exists(dst):
                    skipped += 1
                    print(f'{Y}SKIPPED (name conflict): {rel} -> {os.path.basename(dst)}{X}')
                    continue

                related = []
                if not no_sidecars:
                    for side_name, suffix in sidecars(src):
                        related.append((os.path.join(dp, side_name),
                                        os.path.join(dp, new_stem + suffix)))

                if dry_run:
                    print(f'{G}PREVIEW: {rel} -> {os.path.basename(dst)}{X}')
                    continue

                try:
                    # Rename the video first, then matching sidecar files.
                    if safe_move(src, dst):
                        renamed += 1
                        print(f'{G}RENAMED: {rel} -> {os.path.basename(dst)}{X}'
                              f'  [{kind}; {note or ("identified" if identified else "best effort")} ]')
                    for side_src, side_dst in related:
                        if os.path.exists(side_src) and not os.path.exists(side_dst):
                            safe_move(side_src, side_dst)
                except OSError as exc:
                    skipped += 1
                    print(f'{R}RENAME ERROR: {rel}: {exc}{X}')

            # Rename each child folder after its contents have been handled.
            if rename_folders and os.path.abspath(dp) != os.path.abspath(root):
                old_name = os.path.basename(dp)
                cleaned, year = split_title_year(prep(old_name))
                new_name = tidy(f'{cleaned} ({year})' if year else cleaned)
                parent = os.path.dirname(dp)
                dst_dir = os.path.join(parent, new_name) if new_name else dp
                if new_name and new_name != old_name:
                    if dry_run:
                        print(f'{G}FOLDER PREVIEW: {dp} -> {dst_dir}{X}')
                    elif os.path.exists(dst_dir):
                        print(f'{Y}FOLDER SKIPPED (destination exists): {dst_dir}{X}')
                        skipped += 1
                    else:
                        try:
                            if safe_move(dp, dst_dir):
                                folder_renamed += 1
                                print(f'{G}FOLDER RENAMED: {old_name} -> {new_name}{X}')
                        except OSError as exc:
                            skipped += 1
                            print(f'{R}FOLDER RENAME ERROR: {dp}: {exc}{X}')

    except KeyboardInterrupt:
        print(f'\n{Y}Stop requested (Ctrl+C). Finishing safely...{X}')
    finally:
        save_log()

    print('\n' + '=' * 58)
    print(f'{G}LIVE SCAN FINISHED{X}')
    print(f'Scanned video files : {scanned}')
    print(f'Renamed video files : {renamed}')
    print(f'Renamed folders     : {folder_renamed}')
    print(f'Already clean       : {unchanged}')
    print(f'Skipped / errors    : {skipped}')
    if log:
        print(f'Undo log            : {log_path}')
        print(f'Undo command        : python3 {os.path.basename(__file__)} "{root}" --undo')
    if dry_run:
        print(f'{Y}DRY RUN: no files or folders were changed.{X}')


def main():
    global OMDB_KEY, TV_OK

    ap = argparse.ArgumentParser(
        description='AILASH Renamer — Live Scan and Instant Rename (Kali Linux)'
    )
    ap.add_argument('folder', nargs='?', default='.')
    ap.add_argument('--api-key', help='Optional OMDb API key for movies without years.')
    ap.add_argument('--no-recursive', action='store_true', help='Scan only the selected folder.')
    ap.add_argument('--undo', action='store_true', help='Undo the latest rename operation.')
    ap.add_argument('--rename-folders', action='store_true', help='Also rename subfolders after processing their contents.')
    ap.add_argument('--no-sidecars', action='store_true', help='Do not rename matching subtitle and sidecar files.')
    ap.add_argument('--dry-run', action='store_true', help='Preview live scan results without changing anything.')
    a = ap.parse_args()

    root = os.path.abspath(os.path.expanduser(a.folder))
    if not os.path.isdir(root):
        sys.exit(R + f'Folder not found: {root}' + X)
    if a.undo:
        return undo(root)

    OMDB_KEY = a.api_key or os.environ.get('OMDB_API_KEY')
    try:
        http_json('https://api.tvmaze.com/search/shows?q=test', timeout=8)
        print(f'{G}TVMaze connected. Episode titles can be retrieved.{X}')
    except Exception as exc:
        TV_OK = False
        print(f'{Y}TVMaze unavailable ({type(exc).__name__}: {exc}). Filename-based episode titles will be used.{X}')

    live_scan_and_rename(
        root,
        recursive=not a.no_recursive,
        rename_folders=a.rename_folders,
        no_sidecars=a.no_sidecars,
        dry_run=a.dry_run,
    )


if __name__ == '__main__':
    main()
