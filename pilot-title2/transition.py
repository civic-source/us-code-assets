"""One explicitly pinned private Title 2 staging transition."""
EXPECTED={
 'edition':'pl-119-154',
 'locator':'1/2/1/42/8/3',
 'xmlId':'iddcde37d0-3a6e-11f1-a0f3-db3efcbbb4ee',
 'route':'statute/title-2/chapter-25/section-1511/index.html',
 'identifier':'/us/usc/t2/s1511',
 'scope':'e6772097a67d0a49fbc3c1b58c16c4b76e56df1a15dd90708c48e55bc060d953',
 'old':'f260295373795b67cc8a5c8ce01a0994d06e9bb039ac16e00f110e88ebb4e39f','oldBytes':2514,
 'new':'14f83d636f764907e9347ba8add4eb3b7dce8cea8d3590c6eacae37f887b7ca9','newBytes':2715,
}

def effective(rows, receipt, scope):
    if receipt is None:
        return rows
    if receipt!=EXPECTED or scope!=EXPECTED['scope']:
        raise ValueError('foreign transition receipt')
    hits=[r for r in rows if r['locator']==EXPECTED['locator']]
    for key in ('identifier','xmlId','route'):
        if len(hits)!=1 or hits[0][key]!=EXPECTED[key]:
            raise ValueError('foreign transition owner')
    owner=hits[0]
    if owner['digest']!=EXPECTED['old'] or owner['state']!='eligible-private':
        raise ValueError('invalid transition preimage')
    if sum(r.get('route')==owner['route'] and r['state']=='eligible-private' for r in rows)!=1:
        raise ValueError('competing transition route')
    return [dict(r,digest=EXPECTED['new']) if r is owner else r for r in rows]


def verified_stage_receipt(stage, mode):
    import hashlib,json
    if mode not in ('all','private-1511'):
        raise ValueError('invalid expected mode')
    path=stage/'transition.json'
    inventory=json.loads((stage/'manifest.json').read_bytes())
    if mode=='all':
        if path.exists() or path.is_symlink() or path.name in inventory:
            raise ValueError('unexpected transition')
        return None
    if not path.is_file() or path.is_symlink():
        raise ValueError('private transition missing')
    data=path.read_bytes()
    digest=hashlib.sha256(data).hexdigest()
    if inventory.get(path.name)!=[len(data),digest] or json.loads(data)!=EXPECTED:
        raise ValueError('private transition not bound to stage')
    return digest
