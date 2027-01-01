"""Automation boundary over the same operations used by the workbench."""
import argparse
import json
import logging
import sys
from wsgiref.simple_server import make_server, WSGIRequestHandler
from . import vocabulary
from .artifacts import import_file
from .assets import promote
from .config import roots
from .language import validate, resolve
from .language.versions import mint
from .storage import load_language, parse_json


def parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--library', default=argparse.SUPPRESS)
    common.add_argument('--workspace', default=argparse.SUPPRESS)
    p = argparse.ArgumentParser(prog='kinbase-design', parents=[common])
    commands = p.add_subparsers(dest='command', required=True)
    for name in ('vocabulary','validate','resolve','build-preview','mint','import-artifact','promote','serve','check','capture','draft','save-draft','fidelity','questions','answer','export','inventory-check','apply','verify'):
        sub = commands.add_parser(name, parents=[common])
        if name in {'validate','resolve','build-preview','mint','promote','check','export','inventory-check','apply'}:
            sub.add_argument('language_id')
        if name == 'vocabulary':sub.add_argument('--vocabulary')
        if name == 'resolve':
            sub.add_argument('scope')
            sub.add_argument('--state', default='default')
            sub.add_argument('--breakpoint')
        if name == 'apply':
            sub.add_argument('--site', required=True)
            sub.add_argument('--target-dir')
            sub.add_argument('--page-url', action='append', default=[])
            sub.add_argument('--branch', action='store_true')
            sub.add_argument('--request', help='the capability to build, verbatim, for the Factory task')
            sub.add_argument('--verify-page', action='append', default=[], help='page the candidate must pass verify on')
        if name == 'verify':
            sub.add_argument('reference', help='language id, or id@hash for a minted version')
            sub.add_argument('--page', action='append', required=True, help='http(s) address or local HTML file')
            sub.add_argument('--widths');sub.add_argument('--out');sub.add_argument('--inventory')
            sub.add_argument('--no-javascript', action='store_true')
        if name == 'inventory-check':
            sub.add_argument('--inventory', required=True)
        if name in {'export','apply'}:
            sub.add_argument('--adapter', choices=['generic','dtcg-tailwind'], required=True)
        if name in {'build-preview','export'}:
            sub.add_argument('--out', required=True)
        if name == 'check':
            sub.add_argument('--out')
            sub.add_argument('--widths')
            sub.add_argument('--content')
        if name == 'import-artifact':
            sub.add_argument('--file', required=True)
            sub.add_argument('--kind', choices=['image','mock','wireframe','figma-export','dtcg','asset','brief','css','doc'])
        if name == 'capture':
            sub.add_argument('--url', action='append', required=True)
            sub.add_argument('--widths')
        if name == 'draft':
            sub.add_argument('--from', dest='artifacts', action='append', required=True)
            sub.add_argument('--language', required=True)
        if name in {'save-draft','fidelity','questions','answer'}:
            sub.add_argument('draft_id')
        if name == 'answer':
            sub.add_argument('question_id')
            sub.add_argument('candidate_id')
        if name == 'promote':
            sub.add_argument('--artifact', required=True)
            sub.add_argument('--asset-id', required=True)
            sub.add_argument('--kind', choices=['logo','font','image','icon'], required=True)
            sub.add_argument('--variant', required=True)
            sub.add_argument('--weight', type=int)
            sub.add_argument('--style', choices=['normal','italic'])
            sub.add_argument('--family')
        if name == 'serve':
            sub.add_argument('--host', choices=['127.0.0.1'], default='127.0.0.1')
            sub.add_argument('--port', type=int, default=8765)
            sub.add_argument('--wander-preview', metavar='DIRECTORY', help='enable the optional Wander component preview')
    for name in ('revise-language','restore-language','language-history'):
        sub=commands.add_parser(name,parents=[common]);sub.add_argument('language_id')
        if name=='language-history':continue
        if name=='revise-language':sub.add_argument('--changes',required=True)
        else:sub.add_argument('version')
        sub.add_argument('--reason',default='');sub.add_argument('--expected-version')
        sub.add_argument('--out');sub.add_argument('--content')
    feedback=commands.add_parser('feedback-language',parents=[common])
    feedback.add_argument('language_id');feedback.add_argument('--feedback',required=True)
    feedback.add_argument('--scope');feedback.add_argument('--expected-version')
    feedback.add_argument('--out');feedback.add_argument('--content')
    figma = commands.add_parser('figma', parents=[common])
    figma.add_argument('action', choices=['identity', 'pull'])
    figma.add_argument('--file-key')
    figma.add_argument('--version')
    figma.add_argument('--source-node', action='append', default=[])
    figma.add_argument('--render-node', action='append', default=[])
    figma.add_argument('--variables', action='store_true')
    figma.add_argument('--comments', action='store_true')
    evidence = commands.add_parser('evidence-export', parents=[common])
    evidence.add_argument('--artifact', required=True)
    evidence.add_argument('--out', required=True)
    page = commands.add_parser('render-page', parents=[common])
    page.add_argument('language_id')
    page.add_argument('--content', required=True)
    page.add_argument('--out', required=True)
    adaptive = commands.add_parser('render-adaptive', parents=[common])
    adaptive.add_argument('--compact')
    adaptive.add_argument('--wide')
    adaptive.add_argument('--wide-from', type=int)
    adaptive.add_argument('--band', action='append', help='MIN:LANGUAGE; repeat in ascending order')
    adaptive.add_argument('--content', required=True)
    adaptive.add_argument('--out', required=True)
    hooks = commands.add_parser('hooks', parents=[common])
    hooks.add_argument('--vocabulary')
    factory = commands.add_parser('factory-task', parents=[common])
    factory.add_argument('handoff_id')
    factory.add_argument('--run', required=True)
    factory.add_argument('--factory')
    factory.add_argument('--runs')
    factory.add_argument('--budget')
    factory.add_argument('--dry-run', action='store_true')
    mapping = commands.add_parser('map-sections', parents=[common])
    mapping.add_argument('--mapping', required=True)
    mapping.add_argument('--sections', required=True)
    mapping.add_argument('--out', required=True)
    generate = commands.add_parser('generate', parents=[common])
    actions = generate.add_subparsers(dest='generate_action', required=True)
    for name in ('start','interview','moodboard','pair','choose','settled','derive'):
        sub = actions.add_parser(name, parents=[common])
        if name == 'start':
            sub.add_argument('--brief', required=True)
            sub.add_argument('--artifact', action='append', default=[])
        else:sub.add_argument('session')
        if name == 'interview':sub.add_argument('--answers', required=True)
        if name == 'moodboard':
            sub.add_argument('--pin');sub.add_argument('--remove')
        if name == 'choose':
            sub.add_argument('pair');sub.add_argument('choice', choices=['A','B','neither'])
            sub.add_argument('--comment', default='');sub.add_argument('--supersedes')
        if name == 'derive':sub.add_argument('--language', required=True)
    meaning = commands.add_parser('meaning', parents=[common])
    actions = meaning.add_subparsers(dest='meaning_action', required=True)
    for name in ('discover','show','choose','sync','propose','draft','apply','check','impact','define'):
        sub = actions.add_parser(name, parents=[common])
        if name == 'discover':
            sub.add_argument('--corpus', required=True)
            sub.add_argument('--from', dest='artifacts', action='append', required=True)
            sub.add_argument('--only', action='append', default=[])
        elif name == 'check':
            sub.add_argument('language_id');sub.add_argument('--corpus', required=True)
        elif name == 'impact':
            sub.add_argument('token');sub.add_argument('--language');sub.add_argument('--corpus')
        elif name == 'define':
            sub.add_argument('term');sub.add_argument('--corpus')
        else:sub.add_argument('corpus')
        if name == 'choose':
            sub.add_argument('subject');sub.add_argument('--author', required=True)
            sub.add_argument('--accept', action='store_true');sub.add_argument('--gap')
            for member in ('property','emphasis','role','state'):sub.add_argument('--'+member)
            sub.add_argument('--note', default='')
        if name == 'propose':
            sub.add_argument('--author', required=True);sub.add_argument('--subject', action='append', default=[])
        if name == 'draft':
            sub.add_argument('--language', required=True);sub.add_argument('--context')
        if name == 'apply':sub.add_argument('draft_id')
    attention = commands.add_parser('attention', parents=[common])
    actions = attention.add_subparsers(dest='attention_action', required=True)
    for name in ('contract','check','render'):
        sub = actions.add_parser(name, parents=[common]);sub.add_argument('--contract', default='v1')
        if name != 'contract':sub.add_argument('--feed', required=True)
        if name == 'render':sub.add_argument('--out', required=True)
    return p


def output(value):
    print(json.dumps(value, ensure_ascii=False, allow_nan=False))


def main(argv=None):
    args = parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(name)s %(message)s')
    try:
        library, workspace = roots(getattr(args, 'library', None), getattr(args, 'workspace', None))
        if args.command in {'revise-language','restore-language','language-history','feedback-language'}:
            from .language.revisions import revise,restore,history
            if args.command=='feedback-language':
                from .language.feedback import feedback
                result=feedback(library,args.language_id,args.feedback,scope=args.scope,expected_version=args.expected_version,out=args.out,content=args.content)
            elif args.command=='language-history':result=history(library,args.language_id)
            else:
                operation=revise if args.command=='revise-language' else restore
                value=parse_json(args.changes) if args.command=='revise-language' else args.version
                result=operation(library,args.language_id,value,reason=args.reason,expected_version=args.expected_version,out=args.out,content=args.content)
            output(result)
            return 1 if result.get('accepted') is False or result.get('rendered',{}).get('built') is False or result.get('rendered',{}).get('validated') is False else 0
        elif args.command == 'factory-task':
            from .export.factory import submit
            result = submit(library,workspace,args.handoff_id,args.run,args.factory,args.runs,args.budget,args.dry_run)
            output(result)
            return 0 if args.dry_run or result['exit']==0 else 1
        elif args.command == 'render-page':
            from .content import render_page
            result = render_page(library,args.language_id,args.content,args.out)
            output(result)
            return 0 if result['validated'] else 1
        elif args.command == 'render-adaptive':
            from .content.adaptive import render_adaptive, render_adaptive_bands
            if args.band:
                if any(value is not None for value in (args.compact,args.wide,args.wide_from)):
                    raise ValueError('Choose either --band or compact/wide options')
                result = render_adaptive_bands(library, args.band, args.content, args.out)
            else:
                if any(value is None for value in (args.compact,args.wide,args.wide_from)):
                    raise ValueError('Specify --compact, --wide and --wide-from, or repeat --band')
                result = render_adaptive(library, args.compact, args.wide, args.wide_from, args.content, args.out)
            output(result)
            return 0 if result['validated'] else 1
        elif args.command == 'map-sections':
            from .content.mapping import map_sections
            result = map_sections(args.mapping,args.sections,args.out)
            output({key:result[key] for key in ('out','blocks','unmapped','findings')})
            return 0 if result['accepted'] else 1
        elif args.command == 'hooks':
            output(vocabulary.hook_contract(vocabulary.load(library,args.vocabulary)))
        elif args.command == 'evidence-export':
            from .design_evidence import export
            output(export(workspace, args.artifact, args.out))
        elif args.command == 'figma':
            from . import figma
            if args.action == 'identity':
                identity = figma.client().get('me')
                output({k: identity.get(k) for k in ('id', 'handle', 'email')})
            else:
                if not args.file_key: raise ValueError('figma pull requires --file-key')
                output(figma.snapshot(workspace, args.file_key, args.version, nodes=args.render_node, variables=args.variables, comments=args.comments, source_nodes=args.source_node))
        elif args.command == 'generate':
            from . import generate
            action=args.generate_action
            if action=='start':result=generate.start(library,workspace,args.brief,args.artifact)
            elif action=='interview':result=generate.interview(workspace,args.session,parse_json(args.answers))
            elif action=='moodboard':result=generate.moodboard(library,workspace,args.session,args.pin,args.remove)
            elif action=='pair':result=generate.pair(library,workspace,args.session)
            elif action=='choose':result=generate.choose(workspace,args.session,args.pair,args.choice,args.comment,args.supersedes)
            elif action=='settled':result=generate.settled(workspace,args.session)
            else:result=generate.derive(library,workspace,args.session,args.language)
            output(result)
            if isinstance(result,dict) and result.get('accepted') is False:return 1
        elif args.command == 'meaning':
            from . import meaning
            action=args.meaning_action
            if action=='discover':result=meaning.discover(library,workspace,args.corpus,args.artifacts,args.only)
            elif action=='show':result=meaning.show(library,workspace,args.corpus)
            elif action=='choose':
                chosen={m:getattr(args,m) for m in ('property','emphasis','role','state') if getattr(args,m)}
                result=meaning.choose(library,workspace,args.corpus,args.subject,args.author,chosen or None,args.gap,args.accept,args.note)
            elif action=='sync':result=meaning.sync(library,workspace,args.corpus)
            elif action=='propose':result=meaning.propose(library,workspace,args.corpus,args.author,args.subject)
            elif action=='draft':result=meaning.draft(library,workspace,args.corpus,args.language,args.context)
            elif action=='apply':result=meaning.apply(library,workspace,args.corpus,args.draft_id)
            elif action=='check':result=meaning.check(library,workspace,args.language_id,args.corpus)
            elif action=='impact':result=meaning.impact(library,args.token,args.language,workspace,args.corpus)
            else:result=meaning.define(library,args.term,workspace,args.corpus)
            output(result)
            if isinstance(result,dict) and result.get('accepted') is False:return 1
        elif args.command == 'attention':
            from . import attention
            if args.attention_action=='contract':
                contract=attention.load(library,args.contract);findings=attention.validate(contract)
                result={**contract,'accepted':not findings,'findings':findings}
            elif args.attention_action=='check':result=attention.check(library,args.feed,args.contract)
            else:result=attention.render(library,args.feed,args.out,args.contract)
            output(result)
            return 0 if result['accepted'] else 1
        elif args.command == 'vocabulary':
            output(vocabulary.load(library,args.vocabulary))
        elif args.command == 'validate':
            result = validate(library, args.language_id)
            output(result)
            return 0 if result['accepted'] else 1
        elif args.command in {'resolve', 'build-preview'}:
            document = load_language(library,args.language_id)
            result = validate(library, args.language_id,document)
            if not result['accepted']:
                output(result)
                return 1
            if args.command == 'resolve':
                output(resolve(document, vocabulary.load(library, document['vocabulary']), args.scope, args.state, args.breakpoint))
            else:
                from .render import build_preview
                identity={}
                build_preview(library, args.language_id, args.out,document=document,render_inputs=identity)
                output({'language': args.language_id, 'built': True,'render_inputs':identity})
        elif args.command == 'apply':
            from .export.handoff import apply
            output(apply(library,workspace,args.language_id,args.site,args.adapter,args.target_dir,args.page_url,args.branch,args.request,args.verify_page))
        elif args.command == 'verify':
            from .verify import verify
            result=verify(library,workspace,args.reference,args.page,args.out,args.widths,args.inventory,not args.no_javascript)
            output(result)
            return 0 if result['accepted'] else 1
        elif args.command == 'inventory-check':
            from .inventory import inventory_check
            result=inventory_check(library,args.language_id,args.inventory)
            output(result)
            return 0 if result['accepted'] else 1
        elif args.command == 'export':
            from .export import export
            result = validate(library, args.language_id)
            if not result['accepted']:
                output(result)
                return 1
            output(export(library, args.language_id, args.adapter, args.out))
        elif args.command == 'check':
            from .checks import check
            result = check(library, args.language_id, args.out, args.widths,args.content)
            output(result)
            return 0 if result['accepted'] else 1
        elif args.command == 'mint':
            result = mint(library, args.language_id)
            output(result)
            return 0 if 'ref' in result else 1
        elif args.command == 'import-artifact':
            output({'artifact': import_file(workspace, args.file, args.kind)})
        elif args.command == 'capture':
            from .artifacts.capture import capture
            output(capture(workspace,args.url,args.widths))
        elif args.command in {'draft','save-draft','questions','answer','fidelity'}:
            from .ingest import draft,save_draft,questions,answer
            if args.command=='draft':result=draft(library,workspace,args.artifacts,args.language)
            elif args.command=='save-draft':result=save_draft(library,workspace,args.draft_id)
            elif args.command=='questions':result=questions(workspace,args.draft_id)
            elif args.command=='answer':result=answer(library,workspace,args.draft_id,args.question_id,args.candidate_id)
            else:
                from .ingest.fidelity import fidelity
                result=fidelity(library,workspace,args.draft_id)
            output(result)
            if isinstance(result,dict) and result.get('accepted') is False:return 1
        elif args.command == 'promote':
            output(promote(library, workspace, args.language_id, args.artifact, args.asset_id,
                           args.kind, args.variant, args.weight, args.style, args.family))
        elif args.command == 'serve':
            from .workbench import create_app
            class RequestHandler(WSGIRequestHandler):
                def log_message(self, format, *values):
                    logging.getLogger('kinbase_design.server').info('request result=%s', (format % values)[:200])
            app = create_app(library, workspace, wander_preview=args.wander_preview)
            with make_server(args.host, args.port, app, handler_class=RequestHandler) as server:
                print(f'listening http://{args.host}:{server.server_port}/', flush=True)
                server.serve_forever()
        return 0
    except (ValueError, OSError, KeyError) as exc:
        if args.command == 'factory-task':
            print(' '.join(str(exc).split()), file=sys.stderr)
            return 1
        output({'error': str(exc)})
        logging.getLogger(__name__).error('operation_failed command=%s language=%s error=%s', args.command, getattr(args,'language_id','-'), str(exc)[:300])
        return 2


if __name__ == '__main__':
    sys.exit(main())
