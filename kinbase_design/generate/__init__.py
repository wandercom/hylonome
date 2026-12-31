"""Guided generate application operations shared by CLI and workbench."""
from dataclasses import asdict
from ..config import generate_config
from . import sessions
from .sessions import interview,choose,settled
from .dimensions import DOMAINS,seeds,alternatives
from .resources import prepare
from .candidates import materialize
from .planning import pair,baseline,starting_values
from .specimens import filename


def start(library,workspace,brief,artifacts=(),settings=None):
    if not isinstance(brief,str) or not brief.strip() or len(brief)>16000:raise ValueError('Brief must contain 1–16000 characters')
    settings=settings or generate_config();session=sessions.new_id('session')
    state={'id':session,'brief':brief,'interview':{},'artifacts':list(artifacts),'moodboard':[],
           'pairs':{},'settings':asdict(settings),'created':sessions.now(),'mapping':'heuristic'}
    state['resources']=prepare(library,workspace,session,artifacts)
    from ..kinbase import status,fixed_inputs,fixed_dimensions
    snapshot=status(library)
    state['resources']['kinbase']=snapshot
    fixed_inputs(snapshot)  # Detect incompatible authoritative values before offering choices.
    fixed=fixed_dimensions(snapshot)
    values=state['seeds']=seeds(brief,state['resources'])
    for d in DOMAINS:
        if d in fixed:continue
        av,bv=alternatives(d,values[d])
        for n,v in enumerate((av,bv)):
            state['moodboard'].append({'id':d+'-'+str(n+1),'kind':'type pairing' if d=='type-pairing' else 'palette' if d in {'hue-family','saturation','value-contrast'} else 'texture / accent' if d=='whimsy' else 'shape / rhythm' if d in {'shape','density'} else 'typography / tone',
                                      'values':{d:v},'pinned':False,'removed':False})
    for asset,entry in state['resources']['assets'].items():
        state['moodboard'].append({'id':asset,'kind':entry['kind'],'asset':asset,'pinned':False,'removed':False})
    sessions.create(workspace,state)
    return {'session':session,'seeds':values,'fixed':fixed}


def moodboard(library,workspace,session,pin=None,remove=None):
    with sessions.locked(workspace,session) as (state,active,save):
        for value,action in ((pin,'pinned'),(remove,'removed')):
            if value:
                item=next((i for i in state['moodboard'] if i['id']==value),None)
                if item is None:raise ValueError('Unknown mood board item')
                item[action]=True
                if action=='pinned':item['removed']=False
        if pin or remove:save()
        base=starting_values(state,sessions.preferences(state,active)['settled'])
        for item in state['moodboard']:
            if 'values' in item:
                candidate=materialize(library,workspace,state,{**base,**item['values']})
                item['preview']=candidate['preview'];item['hash']=candidate['hash']
                item['specimen']=filename(next(iter(item['values'])))
            elif 'asset' in item:
                detail=state['resources']['assets'][item['asset']]['variants']['primary']
                item['file']=detail['file'];item['format']=detail['format']
        save()
    return state['moodboard']


def interview_samples(library,workspace,session):
    with sessions.locked(workspace,session) as (state,active,_):
        fixed=sessions.preferences(state,active)['settled']
        base=starting_values(state,fixed)
    result=[];count=state['settings']['candidates_per_question']
    for d in DOMAINS:
        if fixed.get(d,{}).get('fixed'):continue
        a,b=alternatives(d,base[d]);domain=DOMAINS[d]
        extras=domain if d=='type-pairing' else [a+(b-a)*fraction for fraction in (1/3,2/3,.5)]
        options=[base[d],a,b,*extras]
        values=list(dict.fromkeys(options))[:count]
        candidates=[{**materialize(library,workspace,state,{**base,d:v}),'selected':v==base[d]} for v in values]
        result.append({'dimension':d,'specimen':filename(d),'candidates':candidates})
    return result


from .derive import derive
