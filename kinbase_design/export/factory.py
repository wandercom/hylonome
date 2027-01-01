"""Submit an existing Apply branch through Factory's ordinary command line."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from ..builder import builder_identity, builder_label
from ..config import APPLY_GIT_TIMEOUT_SECONDS, FACTORY_TIMEOUT_SECONDS
from ..kinbase import recorded_sign_off
from ..language.versions import digest
from ..storage import identifier, inside, load_language, write_json
from . import contract
from .handoff import git, read_handoff, sign_off_line, target_directory, target_repository, verify_command


CONSTRAINTS = [
    'The export files are already committed at the pinned commit under target_dir; do not alter them.',
    "Add the generic semantic hooks from hooks.json (kinbase-hooks/1) to the site's own maintained components: data-kd-construct on each matching component root and construct-qualified data-kd-slot values on its parts. Choose the closest construct for each existing component and list components with no matching construct instead of inventing new ones.",
    "Load the exported stylesheets using the site's existing build conventions.",
    'Do not change text, links, controls, images or reading order. Do not hide or reorder content to achieve a design; hooks are additive attributes.',
    'Resolve or report each hand-off finding listed below with its rule and location.',
    'Validate the real site build after integration; screenshots from the hand-off show stylesheet injection only.',
    'No push, merge, remote pull request or deployment is authorized by this directive.',
]
ACCEPTANCE = [
    'Report the real site build command and its result, plus any integration checks performed.',
    'Confirm that applied construct and slot attributes match the exported hook contract; list unmatched components.',
    'Confirm that the committed export files are unchanged and their stylesheets load through the site build.',
    'Confirm that text, links, controls, images and reading order are preserved, with no hidden or reordered content.',
    'Report the resolution or remaining limitation for every hand-off finding.',
    'The Orchestrator and System One must compare Design attribution with the retained hand-off and pinned export metadata. Report unknown or conflicting provenance without substituting the current installed version or blocking work merely because older provenance is absent.',
    'For any separately authorized resulting PR, preserve the verified Design builder name/version as the producer of the design outputs alongside the actual implementation builder. Never substitute the target project release version or infer an older producer from the current installation.',
]


def rules(request):
    """A request may ask for new content, so the two rules that preserve content stop at its edge."""
    constraints,acceptance = list(CONSTRAINTS),list(ACCEPTANCE)
    if request:
        constraints[3] = 'Outside what the request asks for, do not change'+constraints[3].removeprefix('Do not change')
        acceptance[3] = acceptance[3].removesuffix('.')+', outside what the request asks for.'
    return constraints,acceptance


def read_commit(repo, problem, *args):
    """Read exact bytes; Apply's text Git helper strips output whitespace."""
    try:
        result = subprocess.run(['git','-c','core.hooksPath=/dev/null','-C',str(repo),*args],
                                capture_output=True,timeout=APPLY_GIT_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        raise ValueError('Export verification timed out') from None
    if result.returncode:raise ValueError(problem)
    return result.stdout


def committed_file(repo, commit, path):
    return read_commit(repo,'Export file absent at the hand-off commit: '+path,'show',commit+':'+path)


def paths_below(listing, target):
    """The names under the target directory in a NUL-separated Git listing."""
    paths = (os.fsdecode(path) for path in listing.split(b'\0'))
    return {path.removeprefix(target+'/') for path in paths if path.startswith(target+'/')}


def checked_contract(record, bundle, repo, commit, target):
    """The commit says which contract files exist; the record and the bundle copies must both agree."""
    names,copies = record.get('contract_files',[]),bundle/'contract'
    committed = paths_below(read_commit(repo,'The contract cannot be read at the hand-off commit: '+commit,'--literal-pathspecs',
        'ls-tree','-r','-z','--name-only','--full-tree',commit,'--',target+'/'+contract.FOLDER),target)
    # Hand-offs from before the contract have no list, no folder and no contract in their commit.
    if names==[] and not committed and not copies.exists() and not copies.is_symlink():return []
    if not isinstance(names,list) or any(not isinstance(n,str) for n in names) or len(set(names))!=len(names):
        raise ValueError('Hand-off contract manifest is invalid')
    copies = inside(bundle,'contract')
    held = {contract.FOLDER+'/'+p.relative_to(copies).as_posix() for p in copies.rglob('*') if p.is_file()}
    differences = [place+' '+verb+' '+', '.join(code(path) for path in sorted(paths))
                   for place,found in (('the manifest',set(names)),('the copies',held))
                   for verb,paths in (('without',committed-found),('with extra',found-committed)) if paths]
    if differences:raise ValueError('Hand-off contract differs from its commit: '+'; '.join(differences))
    if not {contract.GUIDE,contract.ORACLE}<=committed:raise ValueError('Hand-off contract is incomplete')
    files = []
    for name in sorted(names):
        data = inside(copies,name.removeprefix(contract.FOLDER+'/')).read_bytes()
        path = target+'/'+name
        if committed_file(repo,commit,path)!=data:
            raise ValueError('Contract differs from the hand-off copy: '+path)
        files.append({'path':path,'sha256':hashlib.sha256(data).hexdigest(),
                      'role':'tester-only' if name==contract.ORACLE else 'contract'})
    return files


def checked_handoff(library, workspace, handoff_id):
    try:record = read_handoff(workspace,handoff_id)
    except (ValueError,OSError):
        raise ValueError('factory-task requires a hand-off created with --branch') from None
    local = record.get('local_branch') if isinstance(record,dict) else None
    if not isinstance(local,dict) or not local.get('branch') or not local.get('commit'):
        raise ValueError('factory-task requires a hand-off created with --branch')
    language_id, separator, version = str(record.get('language','')).partition('@')
    if not separator:raise ValueError('Stale hand-off: the language version is absent')
    document = load_language(library,language_id)
    if digest(document)!=version:
        raise ValueError('Stale hand-off: the current language version differs')
    repo = target_repository(record['site'])
    branch,commit = local['branch'],local['commit']
    if branch!=record['branch']:raise ValueError('Hand-off branch identity differs')
    git(repo,'check-ref-format','refs/heads/'+branch)
    try:tip = git(repo,'rev-parse','--verify','refs/heads/'+branch)
    except ValueError:raise ValueError('Hand-off local branch was deleted') from None
    if tip!=commit:raise ValueError('Hand-off local branch moved from the recorded commit')
    target = target_directory(record['target_dir'])
    bundle = inside(workspace,'handoffs',identifier(handoff_id))
    names = record.get('export_files')
    if not isinstance(names,list) or not names or any(not isinstance(n,str) or not n for n in names):
        raise ValueError('Hand-off export manifest is missing or invalid')
    if len(set(names))!=len(names) or 'hooks.json' not in names:
        raise ValueError('Hand-off export manifest is incomplete')
    copies = inside(bundle,'export')
    if set(names)!={p.relative_to(copies).as_posix() for p in copies.rglob('*') if p.is_file()}:
        raise ValueError('Hand-off export copies are partial or changed')
    # The target directory may hold files of the site, so only what this commit wrote must be listed.
    written = paths_below(read_commit(repo,'The export cannot be read at the hand-off commit: '+commit,
        'diff-tree','--root','-r','-z','--no-commit-id','--name-only','--no-renames','--diff-filter=d',commit),target)
    unlisted = sorted(name for name in written-set(names) if not name.startswith(contract.FOLDER+'/'))
    if unlisted:raise ValueError('Hand-off export manifest lacks committed files: '+', '.join(map(code,unlisted)))
    files = []
    export_bytes = {}
    for name in sorted(names):
        name = target_directory(name)
        data = inside(copies,name).read_bytes()
        path = target+'/'+name
        if committed_file(repo,commit,path)!=data:
            raise ValueError('Export differs from the hand-off copy: '+path)
        files.append({'path':path,'sha256':hashlib.sha256(data).hexdigest()})
        export_bytes[name] = data
    contract_files = checked_contract(record,bundle,repo,commit,target)
    # Reuse the bytes already checked against Git. Attribution findings are
    # reported separately; absent historical identity is not an execution gate.
    record = dict(record)
    builder = builder_identity(record.get('builder'))
    lines = export_bytes.get('ATTRIBUTION.txt', b'').decode(errors='replace').splitlines()
    match = re.search(r'(?:^|; )Design artifacts generated by Kinbase Design v([0-9][A-Za-z0-9.+-]*)$',
                      lines[0] if lines else '')
    evidence = [builder, {'name':'Kinbase Design','version':match[1]} if match else None]
    if 'tokens.json' in export_bytes:
        try:
            evidence.append(builder_identity(json.loads(export_bytes['tokens.json'])['$extensions']['kinbase-design'].get('builder')))
        except (ValueError, KeyError, TypeError, AttributeError):
            evidence.append(None)
    known = [value for value in evidence if value is not None]
    conflicting = any(value != known[0] for value in known) or (record.get('builder') is not None and builder is None)
    record['builder_status'] = 'conflicting' if conflicting else 'unknown' if None in evidence else 'consistent'
    record['builder'] = builder if record['builder_status'] == 'consistent' else None
    # Apply's own answer, and only if it speaks for the version just checked. Kinbase is not asked again.
    record['sign_off'] = recorded_sign_off(record.get('sign_off'),record['language'])
    return record,bundle,repo,document,files,contract_files


def code(value):
    # Keep arbitrary repository-relative names on one inert Markdown line.
    return '`'+json.dumps(str(value),ensure_ascii=True).replace('`','\\u0060')+'`'


def directive(record, document, files, contract_files, run_id):
    review = record['findings']
    request = record.get('request') or None
    constraints,acceptance = rules(request)
    guide = oracle = command = None
    if contract_files:
        guide,oracle = (record['target_dir']+'/'+name for name in (contract.GUIDE,contract.ORACLE))
        command = verify_command(record)
    metadata = {'schema':'kinbase-design-directive/1','handoff':record['id'],
                'language':record['language'],'adapter':record['adapter'],'vocabulary':document['vocabulary'],
                'builder':record['builder'],'builder_status':record['builder_status'],'sign_off':record['sign_off'],
                'target_dir':record['target_dir'],'branch':record['local_branch']['branch'],
                'commit':record['local_branch']['commit'],'hooks':record['target_dir']+'/hooks.json',
                'files':files,'findings':{'accepted':review['accepted'],'count':len(review['findings'])},
                'contract':guide,'oracle':oracle,'contract_files':contract_files,'request':request,
                'verify_pages':record.get('verify_pages') or [],'acceptance_command':command,
                'constraints':constraints,'acceptance':acceptance}
    payload = json.dumps(metadata,ensure_ascii=True,sort_keys=True,indent=2).replace('`','\\u0060')
    lines = ['<!-- kinbase-design-directive/1 -->',
             '# Apply '+code(record['language'])+' to this repository at '+code(record['target_dir']),
             '', builder_label(record['builder']), 'Design attribution: '+record['builder_status'], sign_off_line(record), '', 'Factory run: '+code(run_id), '', '```json kinbase-design-directive',payload,'```','']
    if request:
        lines.extend(['## Requested capability','',*['> '+line for line in request.splitlines()],''])
    lines.extend(['## Instructions',''])
    lines.extend(str(i)+'. '+rule for i,rule in enumerate(constraints,1))
    if contract_files:
        lines.extend(['','## Design contract','',
                      '- '+code(guide)+': the markup rules, the constructs and the values that exist. Build from it and from the markup beside it.',
                      '- '+code(oracle)+': the expected values. Tester only. Withhold it from the Coder.','',
                      'These files are already committed. Do not alter them.'])
    lines.extend(['','## Hand-off findings',''])
    for finding in review['findings']:
        file = str(finding.get('file',''))
        # Normal Apply findings are already library/repository-relative. Never
        # transport an absolute workspace or library location into a task.
        if Path(file).is_absolute():file = Path(file).name
        lines.append('- '+code(finding['rule'])+' at '+code(file+'#'+finding.get('pointer','')))
    if not review['findings']:lines.append('No hand-off findings.')
    lines.extend(['','## Acceptance',''])
    lines.extend('- '+rule for rule in acceptance)
    if command:
        # A target directory may hold backticks; a longer fence keeps the command one exact line.
        fence = '`'*max(3,1+max(map(len,re.findall('`+',command)),default=0))
        lines.extend(['','## Design compliance check','',
                      'Run this from the root of the exact candidate, with the page built or served:','',fence+'sh',command,fence,'',
                      ('' if record.get('verify_pages') else 'Replace `PAGE` with the address or built HTML file of each page under test. ')+
                      'For this check, exit 0 is required and exit 2 is never a pass. Exit 1 lists the findings. Exit 2 means that the check could not run.'])
    return ('\n'.join(lines)+'\n').encode('utf-8')


def stderr_tail(stream):
    stream.seek(0,os.SEEK_END)
    stream.seek(max(0,stream.tell()-8000))
    return stream.read().decode('utf-8',errors='replace')[-2000:]


def submit(library, workspace, handoff_id, run_id, factory=None, runs=None, budget=None, dry_run=False):
    if not re.fullmatch(r'[a-z0-9][a-z0-9._-]{0,63}',run_id):
        raise ValueError('RUN_ID must be 1–64 characters of [a-z0-9][a-z0-9._-]*')
    record,bundle,repo,document,files,contract_files = checked_handoff(library,workspace,handoff_id)
    entrypoint = factory if factory is not None else os.environ.get('KINBASE_DESIGN_FACTORY')
    if not dry_run:
        if not entrypoint:raise ValueError('Factory entrypoint is required (--factory or KINBASE_DESIGN_FACTORY)')
        entrypoint = Path(entrypoint).expanduser().resolve()
        if not entrypoint.is_file() or not os.access(entrypoint,os.X_OK):
            raise ValueError('Factory entrypoint must be an executable regular file')
    data = directive(record,document,files,contract_files,run_id)
    path = inside(bundle,'directive.md');path.write_bytes(data)
    submission = {'schema':'kinbase-design-factory-submission/1','handoff':handoff_id,'run':run_id,
                  'builder':record['builder'],'builder_status':record['builder_status'],'directive':str(path),'directive_sha256':hashlib.sha256(data).hexdigest(),
                  'repository':None,'commit':record['local_branch']['commit'],
                  'invoked':False,'exit':None,'stderr_tail':''}
    if not dry_run:
        worktree = bundle/'factory-repo'
        if worktree.exists() or worktree.is_symlink():raise ValueError('Factory repository path already exists')
        git(repo,'worktree','add',str(worktree),record['local_branch']['branch'])
        if git(worktree,'rev-parse','HEAD')!=submission['commit']:
            raise ValueError('Hand-off branch moved while creating the Factory worktree')
        submission['repository'] = str(worktree)
        command = [str(entrypoint),run_id,str(path),'--repo',str(worktree)]
        if runs is not None:command.extend(['--runs',str(runs)])
        if budget is not None:command.extend(['--budget',str(budget)])
        with tempfile.TemporaryFile() as errors:
            try:
                result = subprocess.run(command,stdout=subprocess.DEVNULL,stderr=errors,timeout=FACTORY_TIMEOUT_SECONDS)
                submission.update(invoked=True,exit=result.returncode)
            except subprocess.TimeoutExpired:
                submission.update(invoked=True,timeout=True)
            except OSError as exc:
                submission['stderr_tail'] = str(exc)[-2000:]
            if submission['invoked']:submission['stderr_tail'] = stderr_tail(errors)
    write_json(inside(bundle,'factory-submission.json'),submission)
    return submission
