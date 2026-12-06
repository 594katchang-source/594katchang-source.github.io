"""Validate public Git snapshots and build only approved website assets.

This file contains no machine-specific paths, credentials or private work notes.
"""
import argparse
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
POLICY = '.publication/policy.json'
PRIVATE_PARTS = {'work', '.codex', '.agents', '.antigravity', '.gemini', 'node_modules', '__pycache__', 'source', 'render', 'backup', 'backups'}
PRIVATE_NAMES = {'agent.md', 'agents.md', 'project-worklog.md', 'server.ps1', 'update-data.ps1'}
PRIVATE_EXT = {'.docx', '.doc', '.xlsx', '.xls', '.csv', '.pdf', '.zip', '.7z', '.pem', '.key', '.p12', '.pfx', '.env', '.ps1'}
TEXT_EXT = {'.html', '.js', '.mjs', '.css', '.json', '.txt', '.md', '.py', '.yml', '.yaml', '.svg'}
DRIVE = re.compile(r'(?<![A-Za-z])[A-Za-z]:[\\/](?!/)[^\s\x60<>\"\)）]+')
SECRETS = re.compile(rb'-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED )?PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{30,255}|github_pat_[A-Za-z0-9_]{50,255}|GOCSPX-[A-Za-z0-9_-]{20,}|1//[A-Za-z0-9_-]{40,}|(?:AKIA|ASIA)[A-Z0-9]{16}|sk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{40,}|xox[baprs]-[A-Za-z0-9-]{20,}')
PAPER_KEYS = {'id','paperId','kind','evidenceScope','title','authors','journal','year','doi','abstract','legalFullTextUrl','sourceUrl','category','tags','noteTitle','content','cards','completedAt'}

def git(*args, input=None):
    return subprocess.check_output(['git','-C',str(ROOT),*args], input=input)

def blocked_path(name):
    p=PurePosixPath(name)
    return (name.startswith('/') or '\\' in name or '..' in p.parts
        or any(x.casefold() in PRIVATE_PARTS for x in p.parts)
        or p.name.casefold() in PRIVATE_NAMES or p.suffix.casefold() in PRIVATE_EXT
        or (p.suffix.casefold() in {'.json','.yaml','.yml','.toml','.ini','.txt','.env'}
            and bool(re.search(r'(?i)(?:credential|service[_-]?account|secret|\.env(?:\.|$))',p.name))))

def permitted(name, policy):
    if blocked_path(name): return False
    return name in policy['siteFiles'] or name in policy['controlFiles'] or any(re.fullmatch(x,name) for x in policy.get('dynamicFiles',[]))

def content_errors(name, data):
    errors=[]
    if SECRETS.search(data): errors.append('credential/private-key pattern (value omitted)')
    if PurePosixPath(name).suffix.casefold() not in TEXT_EXT: return errors
    text=data.decode('utf-8-sig')
    if name == 'teach/paper-radar/data/papers-public.json':
        doc=json.loads(text)
        if set(doc)-{'schemaVersion','generatedAt','papers'}: errors.append('unapproved document fields')
        rows=doc.get('papers',[])
        if not isinstance(rows,list): return errors+['papers must be an array']
        for row in rows:
            if not isinstance(row,dict) or set(row)-PAPER_KEYS: errors.append('unapproved paper fields'); break
        # JSON decoding catches escaped paths; never log the private value.
        if DRIVE.search(json.dumps(doc,ensure_ascii=False).replace('\\\\','\\')): errors.append('private drive path in public paper data')
        if any(x in text for x in ['site-worker.env','local-approved:','verified-fulltext-cache/']): errors.append('private workflow marker')
    elif name not in {'.publication/guard.py',POLICY} and DRIVE.search(text):
        errors.append('private drive path')
    return errors

def snapshot(revision=None, index=False):
    if index:
        entries={}
        for row in git('ls-files','--stage','-z').split(b'\0'):
            if not row: continue
            header,name=row.split(b'\t',1); mode,oid,stage=header.split()
            if stage!=b'0': raise ValueError('unmerged index')
            entries[name.decode('utf-8')]=(mode.decode(),oid.decode())
        return entries
    entries={}
    for row in git('ls-tree','-rz',revision or 'HEAD').split(b'\0'):
        if not row: continue
        header,name=row.split(b'\t',1); mode,kind,oid=header.split()
        entries[name.decode('utf-8')]=(mode.decode(),oid.decode())
    return entries

def validate(entries):
    if POLICY not in entries: raise ValueError('publication policy missing')
    policy=json.loads(git('cat-file','blob',entries[POLICY][1]))
    errors=[]
    for name,(mode,oid) in entries.items():
        if mode not in {'100644','100755'}: errors.append(name+': symlink/submodule rejected'); continue
        if not permitted(name,policy): errors.append(name+': outside public allowlist'); continue
        for issue in content_errors(name,git('cat-file','blob',oid)): errors.append(name+': '+issue)
    for name in policy['requiredFiles']:
        if name not in entries: errors.append(name+': required website file missing')
    if errors: raise ValueError('\n'.join(errors[:30]))
    return policy

def check_history(revision):
    # Inspect names across the ancestry, including a private file added then deleted.
    names=git('-c','core.quotepath=false','log',revision,'--format=','--name-only','--diff-filter=A').decode('utf-8').splitlines()
    bad=sorted({n for n in names if n and blocked_path(n)})
    if bad: raise ValueError('private files in public ancestry: '+', '.join(bad[:10]))

def build(entries,policy,destination):
    dest=Path(destination).resolve()
    if dest.exists() and any(dest.iterdir()): raise ValueError('build destination must be empty')
    if dest==ROOT or ROOT in dest.parents and any(part in {'assets','blog','teach','admin'} for part in dest.relative_to(ROOT).parts): raise ValueError('unsafe build destination')
    dest.mkdir(parents=True,exist_ok=True)
    count=0
    for name,(mode,oid) in entries.items():
        if name in policy['controlFiles']: continue
        p=dest/name; p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(git('cat-file','blob',oid)); count+=1
    return count

def stage():
    policy=json.loads((ROOT/POLICY).read_text(encoding='utf-8-sig'))
    existing=set(git('ls-files','-z').decode().split('\0'))- {''}
    candidates=set(policy['siteFiles']+policy['controlFiles'])
    # The only automatic expansion is approved blog pages and raster/vector covers.
    for folder in ['blog']:
        candidates.update(p.relative_to(ROOT).as_posix() for p in (ROOT/folder).rglob('*') if p.is_file() and permitted(p.relative_to(ROOT).as_posix(),policy))
    for name in sorted(candidates|existing):
        if not permitted(name,policy):
            if name in existing: raise ValueError(name+': tracked private file; migration required')
            continue
        p=ROOT/name
        if p.is_symlink(): raise ValueError(name+': symlink rejected')
        if p.exists():
            errors=content_errors(name,p.read_bytes())
            if errors: raise ValueError(name+': '+', '.join(errors))
        if p.exists() or name in existing: git('add','--',name)
    validate(snapshot(index=True))

def push_check():
    for line in sys.stdin:
        local_ref,local_sha,remote_ref,remote_sha=line.split()
        if set(local_sha)=={'0'}: raise ValueError('remote deletion requires explicit maintenance')
        if remote_ref!='refs/heads/main' or (local_ref.startswith('refs/heads/') and local_ref!='refs/heads/main'): raise ValueError('only reviewed main publication may be pushed; local archive refs stay local')
        validate(snapshot(local_sha)); check_history(local_sha)
        # Check every new snapshot, so a secret added and removed before push still fails.
        span=local_sha if set(remote_sha)=={'0'} else remote_sha+'..'+local_sha
        commits=git('rev-list',span).decode().splitlines()
        for commit in commits:
            if commit!=local_sha: validate(snapshot(commit))

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--revision'); ap.add_argument('--index',action='store_true')
    ap.add_argument('--stage',action='store_true'); ap.add_argument('--push',action='store_true')
    ap.add_argument('--history',action='store_true'); ap.add_argument('--build')
    args=ap.parse_args()
    if args.stage: stage(); print('PASS: only approved public files staged'); return
    if args.push: push_check(); print('PASS: outgoing public snapshots and ancestry'); return
    entries=snapshot(args.revision,args.index); policy=validate(entries)
    if args.history: check_history(args.revision or 'HEAD')
    built=build(entries,policy,args.build) if args.build else None
    print(json.dumps({'status':'PASS','publicTrackedFiles':len(entries),'deployedFiles':built}))

if __name__=='__main__':
    try: main()
    except (ValueError,KeyError,UnicodeError,json.JSONDecodeError,subprocess.CalledProcessError) as error:
        print('PUBLICATION BLOCKED: '+str(error),file=sys.stderr); sys.exit(1)
