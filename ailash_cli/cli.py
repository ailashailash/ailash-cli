import argparse, os, sys
from . import __version__
from . import tagger
from . import renamer_engine

def main():
    ap=argparse.ArgumentParser(prog='ailash',description='AILASH CLI — Song Tagger + Movie/Series Renamer')
    ap.add_argument('-V','--version',action='version',version=f'AILASH CLI {__version__}')
    sub=ap.add_subparsers(dest='command',required=True)
    p=tagger.add_parser(sub)
    r=sub.add_parser('rename',help='Clean movie and TV episode filenames')
    r.add_argument('folder',nargs='?',default='.');r.add_argument('--api-key',help='Optional OMDb API key');r.add_argument('--no-recursive',action='store_true');r.add_argument('--undo',action='store_true');r.add_argument('--rename-folders',action='store_true');r.add_argument('--no-sidecars',action='store_true');r.add_argument('--dry-run',action='store_true',help='Preview only (default)');r.add_argument('--apply',action='store_true',help='Actually rename files; required to make changes')
    a=ap.parse_args()
    if a.command=='tag':tagger.dispatch(a)
    elif a.command=='rename':
        # The original renamer engine owns its own argument parser and safe undo log.
        argv=[renamer_engine.__file__,a.folder]
        for flag,val in [('--api-key',a.api_key)]:
            if val:argv += [flag,val]
        for flag,on in [('--no-recursive',a.no_recursive),('--undo',a.undo),('--rename-folders',a.rename_folders),('--no-sidecars',a.no_sidecars),('--dry-run',(a.dry_run or not a.apply))]:
            if on:argv.append(flag)
        old=sys.argv;sys.argv=argv
        try:renamer_engine.main()
        finally:sys.argv=old

if __name__=='__main__':main()
