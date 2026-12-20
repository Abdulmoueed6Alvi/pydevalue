"""Read the data a SvelteKit page loads, the way the browser does.

SvelteKit serves a page's `load` data at `<page>/__data.json`. Each node's
`data` is a devalue payload, already parsed as JSON, so `unflatten` reads it.
This script works on a saved response, so it runs without a network call:

    python examples/sveltekit_data.py
"""

from __future__ import annotations

import json

import pydevalue

# What GET /blog/hello/__data.json returns for a page whose load() gives
# { post: { id: 1n, title: "Hi", published: new Date(...), tags: new Set([...]) } }
response = (
    '{"type":"data","nodes":[{"type":"data","data":[{"post":1},{"id":2,"title":3,"published":4,"tags":5},'
    '["BigInt","1"],"Hi",["Date","2026-12-02T10:00:00.000Z"],["Set",6,7],"svelte","python"],"uses":{}}]}'
)

for node in json.loads(response)["nodes"]:
    if node.get("type") == "data":
        post = pydevalue.unflatten(node["data"])["post"]
        print(post["title"], int(post["id"]), post["published"].isoformat(), sorted(post["tags"]))

# And the other way: data for a SvelteKit page from a Python backend.
print(pydevalue.stringify({"post": {"id": pydevalue.BigInt(2), "tags": pydevalue.JSSet(["new"])}}))
