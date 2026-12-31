"""Inspectable candidates use the normal language writer, validator and preview renderer."""
import hashlib
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from ..language.versions import digest
from ..render import build_preview,preview_files
from ..storage import inside,save_language,save_working,read_json,write_json
from ..vocabulary import load
from .sessions import folder
from .theory import language
from .specimens import compositions

SPECIMEN_REVISION = 5


def _complete(target,vocabulary,document):
    def present(name):
        return not (target/name).is_symlink() and inside(target,name).is_file()

    if not present('specimen.json'):return False
    try:marker=read_json(target/'specimen.json')
    except (FileNotFoundError,ValueError):return False
    if not isinstance(marker,dict) or marker.get('revision')!=SPECIMEN_REVISION:return False
    required=('working.json','values.json','language.css','sample.html','swatch.html',
              *vocabulary['context']['pages'],*compositions(document))
    if not all(present(name) for name in required):return False
    # Check every preview URL, but only hash each shared package file once.
    if not inside(target,'assets').is_dir():return False
    packages=set()
    for asset,entry in document.get('assets',{}).items():
        for variant,detail in entry['variants'].items():
            if not present(f'assets/{asset}-{variant}.{detail["format"]}'):return False
            packages.add(detail['file'])
    for name in packages:
        package='assets/'+name
        try:
            if not present(package):return False
            with (target/package).open('rb') as stream:
                if 'sha256/'+hashlib.file_digest(stream,'sha256').hexdigest()!=name:return False
        except OSError:return False
    return True


def _publish(source,target):
    """Replace complete files without writing through links in the old preview."""
    target.mkdir(parents=True,exist_ok=True)
    for path in source.rglob('*'):
        if path.is_file():
            parent=inside(target,path.parent.relative_to(source))
            parent.mkdir(parents=True,exist_ok=True)
            path.replace(parent/path.name)


def materialize(library,workspace,state,values):
    from ..kinbase import apply_dimensions
    values=apply_dimensions(values,state['resources'].get('kinbase',{}))
    vocabulary=load(library)
    document,_,_=language('candidate',vocabulary,values,state['resources'])
    root=folder(workspace,state['id'])
    version=digest(document);target=inside(root,'candidates',version)
    if target!=root/'candidates'/version:raise ValueError('Candidate directory must not be a symlink')
    if not _complete(target,vocabulary,document):
        with TemporaryDirectory(prefix='kinbase-candidate-',dir=root) as temporary:
            stage=Path(temporary);shutil.copytree(inside(library,'vocabulary'),stage/'vocabulary')
            save_language(stage,'candidate',document)
            assets=stage/'languages/candidate/assets'
            shutil.copytree(inside(root,'assets'),assets)
            output=stage/'preview'
            build_preview(stage,'candidate',output)
            # Vocabulary defaults supply public hooks for every advertised effect:
            # error-state.title is attention; listing-card.price is a label;
            # hero/card/form exercise type, surface, spacing, actions and shape.
            specimens=[{'construct':c} for c in ('hero','error-state','listing-card','form')]
            files=preview_files(stage,'candidate',{
                'sample.html':{'title':'Direction sample','instances':[{'construct':'nav'},*specimens,{'construct':'footer'}]},
                'swatch.html':{'title':'Direction specimen','instances':specimens},**compositions(document)})
            for name,data in files.items():
                if name.endswith('.html'):(output/name).write_bytes(data)
            (target/'specimen.json').unlink(missing_ok=True)
            _publish(assets,inside(target,'assets'))
            _publish(output,target)
        save_working(target/'working.json','candidate',document)
        write_json(target/'values.json',values)
        write_json(target/'specimen.json',{'revision':SPECIMEN_REVISION})
    return {'hash':version,'preview':str(target.relative_to(Path(workspace).resolve())),'values':dict(values)}
