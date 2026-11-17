"""Structural grouping and deterministic, source-numbered dependency context."""
import ast

SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def structural_groups(source, records, limit):
    tree = ast.parse(source)
    scopes = [n for n in ast.walk(tree) if isinstance(n, SCOPES)]
    owners = {}
    visible = [r['line_number'] for r in records.values() if not r['hidden']]
    positions = {n:i for i,n in enumerate(visible)}
    for key, record in records.items():
        if record['hidden']:
            continue
        n = record['line_number']
        enclosing = [s for s in scopes if s.lineno <= n <= s.end_lineno]
        small = [s for s in enclosing if sum(s.lineno <= v <= s.end_lineno for v in visible) <= limit]
        owner = (max(small, key=lambda s:s.end_lineno-s.lineno) if small else
                 min(enclosing, key=lambda s:s.end_lineno-s.lineno) if enclosing else tree)
        owners.setdefault(owner, []).append(key)
    chunks = []
    for owner, keys in owners.items():
        # Direct child statements keep loops/branches intact, even over the soft limit.
        units = []
        for key in keys:
            n = records[key]['line_number']
            statement = next((s for s in owner.body if s.lineno <= n <= s.end_lineno), None)
            unit = (statement.lineno, statement.end_lineno) if statement else (n, n)
            if units and units[-1][0] == unit:
                units[-1][1].append(key)
            else:
                units.append((unit, [key]))
        pending = []
        for _, targets in units:
            gap = pending and positions[records[targets[0]]['line_number']] != positions[records[pending[-1]]['line_number']]+1
            if pending and (len(pending)+len(targets)>limit or gap):
                chunks.append((owner,pending)); pending=[]
            pending.extend(targets)
        if pending:
            chunks.append((owner,pending))
    chunks.sort(key=lambda pair:records[pair[1][0]]['line_number'])
    return [{'id':f'cg{i:04d}', 'target_ids':keys,
             'kind':type(owner).__name__ if owner is not tree else 'module'}
            for i,(owner,keys) in enumerate(chunks)]


def lecture_groups(source, records, count=8):
    """Partition top-level statements into balanced contiguous teaching batches.

    Dynamic programming minimizes squared target-count imbalance, favoring
    boundaries before introduce_/review_ functions. Never split a definition.
    """
    tree=ast.parse(source)
    keys=[k for k,r in records.items() if not r['hidden']]
    if not keys: return []
    units=[]
    for key in keys:
        number=records[key]['line_number']
        node=next((n for n in tree.body if min([n.lineno]+[d.lineno for d in getattr(n,'decorator_list',[])]) <= number <= n.end_lineno),None)
        owner=node if node is not None else number
        if units and units[-1][0]==owner: units[-1][1].append(key)
        else: units.append((owner,[key]))
    count=min(count,len(units))
    prefix=[0]
    for _,targets in units: prefix.append(prefix[-1]+len(targets))
    ideal=len(keys)/count
    dp={(0,0):(0,[])}
    for batches in range(1,count+1):
        for end in range(batches,len(units)+1):
            choices=[]
            for start in range(batches-1,end):
                if (batches-1,start) not in dp: continue
                cost,cuts=dp[batches-1,start]
                size=prefix[end]-prefix[start]
                boundary=getattr(units[start][0],'name','')
                penalty=0 if start==0 or boundary.startswith(('introduce_','review_','try_out_')) else ideal*ideal*0.15
                choices.append((cost+(size-ideal)**2+penalty,cuts+[(start,end)]))
            dp[batches,end]=min(choices,key=lambda x:x[0])
    groups=[]
    for i,(start,end) in enumerate(dp[count,len(units)][1]):
        targets=[k for _,ks in units[start:end] for k in ks]
        groups.append({'id':f'cg{i:04d}','target_ids':targets,'kind':'lecture_section',
                       'boundary_reason':'Balanced contiguous top-level AST units; definitions remain intact',
                       'members':[getattr(n,'name',type(n).__name__) for n,_ in units[start:end]]})
    return groups


def relevant_context(source, target_numbers, path):
    """Deterministic bounded static dependency slice; never a whole-file fallback.

    Keep the enclosing function for targets. Follow named definitions at most two
    hops; large helpers/classes contribute signatures rather than entire bodies.
    Missing bodies and dynamic references are disclosed, not silently inferred.
    """
    tree = ast.parse(source)
    lines = source.splitlines()
    nodes = list(ast.walk(tree))
    selected = set(target_numbers)
    reasons = {}
    omitted = []
    functions = [n for n in nodes if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))]

    def span(node):
        start=min([node.lineno]+[d.lineno for d in getattr(node,'decorator_list',[])])
        return set(range(start,node.end_lineno+1))

    def header(node):
        # AST preserves a multiline signature through the first body statement.
        return set(range(min(span(node)),node.body[0].lineno)) or {node.lineno}

    def add(numbers, reason):
        selected.update(numbers)
        reasons[f'{min(numbers)}-{max(numbers)}']=reason

    for number in target_numbers:
        enclosing=[n for n in functions if n.lineno<=number<=n.end_lineno]
        if enclosing:
            owner=min(enclosing,key=lambda n:n.end_lineno-n.lineno)
            add(span(owner),'enclosing target function')
        for cls in (n for n in nodes if isinstance(n,ast.ClassDef) and n.lineno<=number<=n.end_lineno):
            add(header(cls),'enclosing class header')
            # Include class attributes used by methods, but not sibling methods.
            for item in cls.body:
                if isinstance(item,(ast.Assign,ast.AnnAssign)):
                    add(span(item),'enclosing class attribute')

    definitions={}
    for node in nodes:
        names=[]
        if isinstance(node,SCOPES): names=[node.name]
        elif isinstance(node,(ast.Import,ast.ImportFrom)):
            names=[a.asname or (a.name.split('.')[0] if isinstance(node,ast.Import) else a.name) for a in node.names]
        elif isinstance(node,(ast.Assign,ast.AnnAssign)):
            targets=node.targets if isinstance(node,ast.Assign) else [node.target]
            names=[n.id for t in targets for n in ast.walk(t) if isinstance(n,ast.Name)]
        for name in names: definitions.setdefault(name,[]).append(node)

    # Restrict local bindings to enclosing scopes, avoiding same-name variables
    # from unrelated functions. Module definitions are visible everywhere.
    parents={child:parent for parent in nodes for child in ast.iter_child_nodes(parent)}
    def scope(node):
        parent=parents.get(node)
        while parent is not None and not isinstance(parent,SCOPES):
            parent=parents.get(parent)
        return parent
    classes={n.name:n for n in nodes if isinstance(n,ast.ClassDef)}
    def resolve_method(cls,name,seen=None):
        seen=set() if seen is None else seen
        if cls in seen: return []
        seen.add(cls)
        own=[n for n in cls.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name==name]
        if own: return own
        found=[]
        for base in cls.bases:
            if isinstance(base,ast.Name) and base.id in classes:
                found.extend(resolve_method(classes[base.id],name,seen))
        return found
    expanded=set()
    for depth in range(2):
        candidates=set()
        for node in nodes:
            if getattr(node,'lineno',None) not in selected: continue
            if isinstance(node,ast.Name) and isinstance(node.ctx,ast.Load):
                ancestor_scopes=set()
                parent=node
                while parent in parents:
                    parent=parents[parent]
                    if isinstance(parent,SCOPES): ancestor_scopes.add(parent)
                for definition in definitions.get(node.id,[]):
                    if scope(definition) is None or scope(definition) in ancestor_scopes:
                        candidates.add(definition)
            # Resolve self.method within its lexical class only.
            if isinstance(node,ast.Attribute) and isinstance(node.value,ast.Name) and node.value.id in {'self','cls'}:
                parent=node
                while parent in parents:
                    parent=parents[parent]
                    if isinstance(parent,ast.ClassDef):
                        candidates.update(resolve_method(parent,node.attr))
                        break
        for node in sorted(candidates,key=lambda n:(n.lineno,n.end_lineno)):
            if node in expanded: continue
            expanded.add(node)
            numbers=span(node)
            if numbers <= selected: continue
            if isinstance(node,SCOPES) and (len(numbers)>40 or len(selected|numbers)>240):
                numbers=header(node)
                if isinstance(node,ast.ClassDef):
                    for child in node.body:
                        if isinstance(child,SCOPES): numbers.update(header(child))
                omitted.append({'line':node.lineno,'name':node.name,'reason':'large dependency: signatures only'})
            elif len(selected|numbers)>240:
                omitted.append({'line':node.lineno,'reason':'dependency context budget'})
                continue
            add(numbers,'referenced definition/import, hop '+str(depth+1))
    numbered='\n'.join(f'{path}:{n}: {lines[n-1]}' for n in sorted(selected))
    return {'text':numbered, 'line_numbers':sorted(selected), 'reasons':reasons,
            'omitted_dependency_bodies':omitted,
            'limitations':'Static scope/name matching, at most two dependency hops. Large helper bodies are omitted explicitly. Dynamic dispatch and external library bodies are not resolved. Gaps in line numbers denote omitted code. Do not infer unseen implementations.'}
