"""Private mutable interview state and the single append-only choice write path."""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import uuid
from ..storage import inside,identifier,parse_json,read_json,write_json
from ..config import MAX_JSON_BYTES
from .dimensions import DOMAINS,validate_values


def folder(workspace,session):return inside(workspace,'sessions',identifier(session))
def read(workspace,session):return read_json(inside(folder(workspace,session),'session.json'))
def now():return datetime.now(timezone.utc).isoformat()
def new_id(prefix):return prefix+'-'+uuid.uuid4().hex[:16]


@contextmanager
def _choice_lock(root):
    # Session updates and choice appends must see the same pairs and history.
    with inside(root,'choices.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        yield


def create(workspace,state):
    root=folder(workspace,state['id'])
    root.mkdir(parents=True,exist_ok=True)
    with _choice_lock(root):
        path=inside(root,'session.json');log=inside(root,'choices.jsonl')
        if path.exists() or log.exists():raise FileExistsError('Session already exists')
        write_json(path,state)
        log.touch(exist_ok=False)


@contextmanager
def locked(workspace,session,*,full_history=False):
    """Read after locking and publish only from this snapshot, without relocking."""
    root=folder(workspace,session)
    with _choice_lock(root):
        state=read(workspace,session)
        log=_choices(root)
        def save():write_json(inside(root,'session.json'),state)
        yield state,log if full_history else effective(log),save


def choices(workspace,session):
    read(workspace,session)
    return _choices(folder(workspace,session))


def _choices(root):
    path=inside(root,'choices.jsonl')
    if not path.exists():return []
    if path.stat().st_size>MAX_JSON_BYTES:raise ValueError('Choice log exceeds configured JSON limit')
    return [parse_json(line) for line in path.read_text().splitlines() if line.strip()]


def effective(log):
    superseded={c['supersedes'] for c in log if c['supersedes']}
    return [c for c in log if c['id'] not in superseded]


def preferences(state,active):
    result={}
    for choice in active:
        if choice['choice']=='neither':continue
        pair=state['pairs'][choice['pair']];values=pair[choice['choice'].lower()]['values']
        for d in choice['dimensions']:
            prior=result.get(d)
            support=prior['choices'] if prior and prior['value']==values[d] else []
            result[d]={'value':values[d],'choices':support+[choice['id']]}
    from ..kinbase import fixed_dimensions
    for dimension,entry in fixed_dimensions(state['resources'].get('kinbase',{})).items():
        result[dimension]={**entry,'choices':[],'fixed':True}
    return {'settled':result,'unsettled':[d for d in DOMAINS if d not in result]}


def settled(workspace,session):
    with locked(workspace,session) as (state,active,_):
        return {'session':session,**preferences(state,active)}


def interview(workspace,session,answers):
    values=validate_values(answers)
    with locked(workspace,session) as (state,active,save):
        fixed=preferences(state,active)['settled']
        for dimension,value in values.items():
            if fixed.get(dimension,{}).get('fixed') and value!=fixed[dimension]['value']:
                raise ValueError(dimension+' is fixed by Kinbase')
        state['interview'].update(values);save()
    return {'session':session,'answers':state['interview']}


def _validate_offer(state,active,pair_id):
    from .planning import plan,matches
    answered={c['pair'] for c in active}
    if pair_id in answered:raise ValueError('Pair already chosen; use --supersedes to revise it')
    # Match planning.pair against the locked history without generating a replacement.
    if not matches(state['pairs'][pair_id],plan(state,active)):
        raise ValueError('Stale pair. Request a new comparison.')


def choose(workspace,session,pair_id,choice,comment='',supersedes=None):
    if choice not in {'A','B','neither'}:raise ValueError('Choice must be A, B or neither')
    if len(comment)>4000:raise ValueError('Choice comment exceeds 4000 characters')
    root=folder(workspace,session)
    with locked(workspace,session) as (state,active,_):
        if pair_id not in state['pairs']:raise ValueError('Unknown pair')
        if supersedes:
            previous=next((c for c in active if c['id']==supersedes),None)
            if previous is None or previous['pair']!=pair_id:raise ValueError('Supersedes must name an effective choice for this pair')
        else:_validate_offer(state,active,pair_id)
        pair=state['pairs'][pair_id]
        record={'id':new_id('choice'),'round':pair['round'],'pair':pair_id,'a':pair['a']['hash'],'b':pair['b']['hash'],
                'dimensions':pair['dimensions'],'choice':choice,'comment':comment,'supersedes':supersedes,'ts':now()}
        data=json.dumps(record,ensure_ascii=False,allow_nan=False)+'\n';path=inside(root,'choices.jsonl')
        if (path.stat().st_size if path.exists() else 0)+len(data.encode())>MAX_JSON_BYTES:raise ValueError('Choice log exceeds configured JSON limit')
        with path.open('a',encoding='utf-8') as stream:stream.write(data);stream.flush()
    return record
