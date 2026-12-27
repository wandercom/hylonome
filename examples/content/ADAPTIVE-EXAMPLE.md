# One page, three design languages

The synthetic collection example shows how different design languages can
present the same semantic HTML without rewriting its content. It starts with
Harbor and Lantern, then makes a third fictional Editorial style from
Lantern with a lighter paper token.

| Window width (CSS pixels) | Style |
| --- | --- |
| Below 768 | Harbor |
| 768 to below 1440 | Lantern |
| 1440 and above | Editorial Example |

These are illustrative width thresholds, not device-type detection. You can
choose different boundaries and style languages in your own library.

## Run the example

Download a Hylonome source release containing this directory. Install its
matching `kinbase-design` wheel using a Python 3.12+ virtual environment and
the release instructions. Run from the unmodified source directory with the
virtual environment active:

```sh
python examples/content/render-three-band.py --out ./adaptive-example-output
```

The output path must not exist. The command copies only the shipped
example library into the new private scratch directory. It does not use
your configured design library, private original workspace, live service,
or external asset provider.

Open `adaptive-example-output/page/index.html` in a modern browser. The same
HTML loads a distinct local stylesheet for each explicit width band. Inspect
`page/adaptive.json` for the exact immutable language versions and file
digests. The helper verifies the offline bundle resources, not real rendered
layout quality or a guarantee of a particular device's viewport.

To change the example, edit the scratch library's working language and
render a new output path with `kinbase-design render-adaptive`. The source
example remains unchanged; a version history belongs to the new language,
not the language it was derived from.
